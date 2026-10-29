"""Tests for include expansion (§2.6, plan §43 MD-P3): the fetch, the splice and what it records."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from bdutils_mdtyparse import parse, validate
from bdutils_mdtyparse.exceptions import MdtyIncludeError
from bdutils_mdtyparse.includes import FileResolver, Resolver, expand
from bdutils_mdtyparse.language.limits import TRUSTED_LIMITS
from bdutils_mdtyparse.language.reserved import PROVENANCE
from bdutils_mdtyparse.language.writer import write_document

AT = datetime(2026, 1, 1, 12, 0, 0)


class Docs:
    """A resolver over documents built in memory — the host a test plays."""

    def __init__(self, **documents: str) -> None:
        self.documents = {name: parse(text) for name, text in documents.items()}

    def resolve(self, ref: str):
        name = ref.partition(":")[2]
        return self.documents.get(name)


BASE = """> format: mdty
> version: 1.1
> title: Shared parts

Welcome to the shared parts.

# Slots

| name: str | required: bool |
| --- | --- |
| header | true |

# Parts

| name: str |
| --- |
| body |
"""


def page(ref: str = "doc:base", *, only: str = "Slots", alias: str = "Header", after: str = "") -> str:
    """A host document with one include fence — the parameters a test varies."""
    parts = [f"only={only}"] if only else []
    if alias:
        parts.append(f"as={alias}")
    directive = f"```include({ref}{', ' if parts else ''}{', '.join(parts)})\nnote: pinned\n```\n"
    return "> format: mdty\n> version: 1.1\n> title: The page\n\n# Intro\n\nHello.\n\n" + directive + after


PAGE = page()


def test_a_resolver_is_a_plain_protocol_implementation() -> None:
    assert isinstance(Docs(base=BASE), Resolver)


def test_expand_splices_the_sections_and_the_preamble_in_place() -> None:
    expanded = expand(parse(PAGE), Docs(base=BASE), at=AT)
    assert [section.name for section in expanded.datasets] == ["Intro", "Header", PROVENANCE]
    section = expanded.section("Header")
    assert section is not None and [column.name for column in section.columns] == ["name", "required"]
    items = [type(item).__name__ for item in expanded.section("Intro").items]
    assert items == ["Prose", "Prose"]  # the include's own prose took the fence's place
    assert "Welcome to the shared parts." in expanded.section("Intro").prose[1].source


def test_an_include_brings_content_never_the_other_documents_identity() -> None:
    expanded = expand(parse(PAGE), Docs(base=BASE), at=AT)
    assert expanded.meta.title == "The page"
    assert expanded.section("Header").metadata is None
    assert expanded.leading_metadata.format == "mdty"


def test_without_only_every_section_comes_over_and_as_prefixes_them() -> None:
    host = parse(page(only="", alias="Base"))
    expanded = expand(host, Docs(base=BASE), at=AT)
    assert [section.name for section in expanded.datasets] == [
        "Intro",
        "Base.Slots",
        "Base.Parts",
        PROVENANCE,
    ]


def test_a_section_name_the_host_already_has_is_refused() -> None:
    clash = page(only="", alias="", after="\n# Slots\n\nMine.\n")
    with pytest.raises(MdtyIncludeError, match="already declared here"):
        expand(parse(clash), Docs(base=BASE), at=AT)


def test_only_naming_no_section_is_refused() -> None:
    with pytest.raises(MdtyIncludeError, match="only= names no section: Nope"):
        expand(parse(page(only="Nope")), Docs(base=BASE), at=AT)


def test_an_unresolved_reference_is_refused() -> None:
    with pytest.raises(MdtyIncludeError, match="no resolver answers"):
        expand(parse(page()), Docs(other="x"), at=AT)


def test_a_cycle_is_refused() -> None:
    host = parse(page("doc:page"))
    docs = Docs(base=BASE)
    docs.documents["page"] = host
    with pytest.raises(MdtyIncludeError, match="cycle"):
        expand(host, docs, at=AT)


def test_nesting_past_the_limit_is_refused() -> None:
    host = parse(page("doc:one"))
    chain = "> format: mdty\n> version: 1.1\n"
    docs = Docs(
        base=BASE,
        one=chain + "\n# A\n\n```include(doc:two)\n```\n",
        two=chain + "\n# B\n\n```include(doc:base)\n```\n",
    )
    with pytest.raises(MdtyIncludeError, match="nested deeper than 2"):
        expand(host, docs, limits=replace(TRUSTED_LIMITS, include_depth=2), at=AT)


def test_more_includes_than_the_limit_is_refused() -> None:
    host = parse(PAGE.replace("doc:base", "doc:base") + "\n# More\n\n```include(doc:parts)\n```\n")
    with pytest.raises(MdtyIncludeError, match="more than 1 includes"):
        expand(
            host,
            Docs(base=BASE, parts="> format: mdty\n\n# Parts\n\nx\n"),
            limits=replace(TRUSTED_LIMITS, includes=1),
            at=AT,
        )


def test_every_include_leaves_one_imported_provenance_row() -> None:
    expanded = expand(parse(page()), Docs(base=BASE), at=AT, actor="builder")
    section = expanded.section(PROVENANCE)
    assert section is not None and len(section.rows) == 1
    assert section.rows[0][:4] == [1, "builder", "imported", AT]
    assert section.rows[0][5:7] == ["doc:base", "pinned"]
    assert [issue.code for issue in validate(expanded)] == []


def test_a_nested_include_records_a_row_of_its_own() -> None:
    host = parse(page("doc:one", only="", alias=""))
    docs = Docs(one="> format: mdty\n\n# One\n\n```include(doc:base)\n```\n", base=BASE)
    expanded = expand(host, docs, at=AT)
    rows = expanded.section(PROVENANCE).rows
    assert [row[5] for row in rows] == ["doc:one", "doc:base"]
    assert [row[0] for row in rows] == [1, 2]


def test_the_stored_document_keeps_its_include() -> None:
    host = parse(page())
    before = write_document(host)
    expand(host, Docs(base=BASE), at=AT)
    assert write_document(host) == before
    assert host.section(PROVENANCE) is None


def test_an_expanded_document_has_nothing_left_to_expand() -> None:
    expanded = expand(parse(page()), Docs(base=BASE), at=AT)
    again = expand(expanded, Docs(base=BASE), at=AT)
    assert write_document(again) == write_document(expanded)


def test_findings_about_spliced_text_name_the_include() -> None:
    broken = "> format: mdty\n\n# Slots\n\n| name: str [@nope.thing] |\n| --- |\n| a |\n"
    expanded = expand(parse(page(only="", alias="Header")), Docs(base=broken), at=AT)
    issues = validate(expanded)
    assert [issue.source for issue in issues] == ["doc:base"]
    assert issues[0].dataset == "Header"


def test_the_resolved_documents_templates_join_the_host_and_a_clash_is_refused() -> None:
    template = "```template(shared)\n```\n"
    docs = Docs(palette=BASE + "\n" + template, base=BASE)
    clash = parse(page("doc:palette", alias="") + "\n# Extra\n\n" + template)
    with pytest.raises(MdtyIncludeError, match="template 'shared' is already declared here"):
        expand(clash, docs, at=AT)
    expanded = expand(parse(page("doc:palette", alias="")), docs, at=AT)
    assert list(expanded.templates) == ["shared"]
    assert list(parse(page("doc:palette", alias="")).templates) == []  # never a leak between documents


# ── the file resolver ──────────────────────────────────────────────────────


def test_the_file_resolver_reads_beside_its_root(tmp_path: Path) -> None:
    (tmp_path / "base.mdty").write_text(BASE, encoding="utf-8")
    resolver = FileResolver(tmp_path)
    assert isinstance(resolver, Resolver)
    expanded = expand(parse(page("file:base.mdty")), resolver, at=AT)
    assert expanded.section("Header") is not None
    assert resolver.resolve("file:base.mdty") is not None
    assert resolver.resolve("file:absent.mdty") is None
    assert resolver.resolve("doc:base") is None
    assert resolver.resolve("file:") is None


def test_the_file_resolver_never_reads_outside_its_root(tmp_path: Path) -> None:
    outside = tmp_path / "outside.mdty"
    outside.write_text(BASE, encoding="utf-8")
    root = tmp_path / "root"
    root.mkdir()
    resolver = FileResolver(root)
    assert resolver.resolve("file:../outside.mdty") is None
    assert resolver.resolve(f"file:{outside}") is None
    with pytest.raises(MdtyIncludeError, match="no resolver answers"):
        expand(parse(page("file:../outside.mdty")), resolver, at=AT)
