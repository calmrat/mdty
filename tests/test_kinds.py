"""Tests for document kinds — the declaration, its registry and the data-driven check (§10.14)."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from bdutils_mdtyparse import parse
from bdutils_mdtyparse.codes import Code
from bdutils_mdtyparse.exceptions import MdtyError
from bdutils_mdtyparse.kinds import (
    GENERIC_KIND_ID,
    KIND_KEY,
    KIND_VERSION_KEY,
    DocumentKind,
    SectionSpec,
    Shape,
    check_kind,
    document_kind,
    document_kind_version,
    kind_skeleton,
)
from bdutils_mdtyparse.plugins import PluginInfo, PluginRegistry, SimplePlugin, Syntax, default_registry
from bdutils_mdtyparse.plugins.core import GENERIC
from bdutils_mdtyparse.validate import validate
from bdutils_mdtyparse.vocabulary import Param, ParamKind

MEETING = DocumentKind(
    id="meeting",
    title="Meeting record",
    version=2,
    summary="A committee meeting: one row of facts, prose minutes.",
    meta=(Param("committee", ParamKind.STR, required=True),),
    sections=(
        SectionSpec(
            "Meeting",
            Shape.DATASET,
            required=True,
            header="| committee: str | date: date |",
            rows=(1, 1),
        ),
        SectionSpec("Notes", Shape.PROSE, required=True),
        SectionSpec("Topics", header="| key: str | points: int |", extra_columns=True),
    ),
    targets=("mdty",),
)


def _doc(body: str) -> object:
    return parse("> format: mdty\n> version: 1.1\n" + body)


def _codes(issues: list) -> set[str]:
    return {issue.code for issue in issues}


def _meeting(extra: str = "") -> object:
    """A meeting document that satisfies every part of :data:`MEETING` *extra* does not speak about."""
    return _doc(
        "> kind: meeting\n> committee: Planning\n\n"
        "# Meeting\n\n| committee: str | date: date |\n| --- | --- |\n| Planning | 2026-01-05 |\n\n"
        "# Notes\n\nMinutes.\n" + extra
    )


# ── the declaration ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("spec", "reason"),
    [
        (SectionSpec("  "), "empty section name"),
        (SectionSpec("A", rows=(-1, None)), "negative"),
        (SectionSpec("A", rows=(3, 1)), "below its floor"),
        (SectionSpec("A", Shape.PROSE, header="| a: str |"), "declares no columns"),
        (SectionSpec("A", header="| a |"), "does not parse"),
    ],
)
def test_section_spec_rejections(spec: SectionSpec, reason: str) -> None:
    rejection = spec.rejection()
    assert rejection is not None and reason in rejection


def test_a_header_cell_may_carry_an_escaped_pipe() -> None:
    """``enum(x86\\|arm)`` is how a union is spelled inside a table row (§4.2) — a spec must accept one.

    The naive split on every ``|`` cut the type in half and rejected a legitimate header, which is how the
    backoffice's ``bundle-unit`` kind (an ``enum(base|module|template|policy)`` column) failed to register.
    """
    spec = SectionSpec("S", header="| arch: str enum(x86\\|arm) | note: str? |")

    assert spec.rejection() is None


def test_section_spec_matches_exact_and_glob() -> None:
    assert SectionSpec("Notes").matches("Notes")
    assert SectionSpec("Content.*").matches("Content.hero")
    assert not SectionSpec("Content.*").matches("Content")
    assert not SectionSpec("Notes").matches("Notes.extra")


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        (DocumentKind("  ", "T"), "invalid kind id"),
        (DocumentKind("a.b", "T"), "invalid kind id"),
        (DocumentKind("a", "T", version=0), "below 1"),
        (DocumentKind("a", "T", meta=(Param(""),)), "no name"),
        (DocumentKind("a", "T", sections=(SectionSpec("X"), SectionSpec("X"))), "twice"),
        (DocumentKind("a", "T", sections=(SectionSpec(""),)), "empty section name"),
    ],
)
def test_kind_rejections(kind: DocumentKind, reason: str) -> None:
    rejection = kind.rejection()
    assert rejection is not None and reason in rejection


def test_kind_section_prefers_an_exact_name_over_a_glob() -> None:
    kind = DocumentKind("a", "T", sections=(SectionSpec("Content.*"), SectionSpec("Content")))
    assert kind.section("Content") is kind.sections[1]
    assert kind.section("Content.hero") is kind.sections[0]
    assert kind.section("Other") is None


# ── the registry ───────────────────────────────────────────────────────────


def test_registry_indexes_kinds_and_refuses_duplicates() -> None:
    registry = PluginRegistry()
    registry.register(SimplePlugin(PluginInfo("acme.a", "A"), kinds=(GENERIC,)))
    assert registry.kind(GENERIC_KIND_ID) is GENERIC
    assert registry.kind_provider(GENERIC_KIND_ID) == "acme.a"
    assert [kind.id for kind in registry.kinds()] == [GENERIC_KIND_ID]
    with pytest.raises(ValueError, match="already declared"):
        registry.register(SimplePlugin(PluginInfo("acme.b", "B"), kinds=(GENERIC,)))
    with pytest.raises(ValueError, match="invalid kind id"):
        registry.register(SimplePlugin(PluginInfo("acme.c", "C"), kinds=(DocumentKind("Bad Id", "B"),)))


def test_the_generic_kind_is_every_builds_default() -> None:
    registry = default_registry()
    assert registry.kind(GENERIC_KIND_ID) is GENERIC
    assert registry.kind_provider(GENERIC_KIND_ID) == "mdty.core"
    assert GENERIC.version == 1 and GENERIC.extra_sections
    assert check_kind(parse("# Anything\n\nprose\n"), GENERIC) == []


def test_problems_reports_a_kinds_unknown_block_and_target() -> None:
    registry = PluginRegistry()
    registry.register(
        SimplePlugin(
            PluginInfo("acme.a", "A"),
            syntaxes=(Syntax("mdty", "application/x-mdty"),),
            kinds=(
                DocumentKind(
                    "a",
                    "A",
                    sections=(SectionSpec("Notes", Shape.PROSE, blocks=("timeline",)),),
                    targets=("pdf",),
                ),
            ),
        )
    )
    problems = registry.problems()
    assert any("allows block 'timeline'" in problem for problem in problems)
    assert any("targets 'pdf'" in problem for problem in problems)


# ── the check ──────────────────────────────────────────────────────────────


def test_a_document_that_meets_its_kind_has_no_findings() -> None:
    assert check_kind(_meeting(), MEETING) == []


def test_missing_required_section_is_an_error_at_the_metadata() -> None:
    doc = _doc(
        "> kind: meeting\n> committee: Planning\n\n"
        "# Meeting\n\n| committee: str | date: date |\n| --- | --- |\n| Planning | 2026-01-05 |\n"
    )
    issues = check_kind(doc, MEETING)
    assert [issue.code for issue in issues] == [Code.KIND_MISSING_SECTION.value]
    assert issues[0].severity == "error" and issues[0].line == 1


def test_a_section_that_holds_the_wrong_thing_is_an_error() -> None:
    doc = _doc(
        "> format: mdty\n> version: 1.1\n> kind: meeting\n> committee: P\n\n"
        "# Meeting\n\n| committee: str | date: date |\n| --- | --- |\n| P | 2026-01-05 |\n\n"
        "# Notes\n\n| a: int |\n| --- |\n| 1 |\n"
    )
    issues = [issue.message for issue in check_kind(doc, MEETING)]
    assert any("wants 'Notes' as prose" in message for message in issues)


def test_columns_must_match_exactly_or_contain_the_declared_ones() -> None:
    extra = "\n# Topics\n\n| key: str | points: int | note: str |\n| --- | --- | --- |\n| a | 3 | x |\n"
    assert check_kind(_meeting(extra), MEETING) == []  # extra_columns: the declared pair, then anything else
    short = "\n# Topics\n\n| key: str |\n| --- |\n| a |\n"
    issues = check_kind(_meeting(short), MEETING)
    assert [issue.code for issue in issues] == [Code.KIND_COLUMN_MISMATCH.value]
    assert "points" in issues[0].message


def test_row_bounds_are_checked_on_a_dataset() -> None:
    empty = _doc(
        "> format: mdty\n> version: 1.1\n> committee: P\n\n"
        "# Meeting\n\n| committee: str | date: date |\n| --- | --- |\n\n# Notes\n\nx\n"
    )
    issues = check_kind(empty, MEETING)
    assert [issue.code for issue in issues] == [Code.KIND_ROW_RANGE.value]


def test_required_metadata_is_an_error_and_an_undeclared_key_is_a_warning() -> None:
    body = (
        "> kind: meeting\n> note: hi\n\n"
        "# Meeting\n\n| committee: str | date: date |\n| --- | --- |\n| P | 2026-01-05 |\n\n"
        "# Notes\n\nx\n"
    )
    doc = _doc(body)  # `note` is line 4: after the file start's format/version, the kind, then the note
    issues = check_kind(doc, MEETING)
    assert {issue.code for issue in issues} == {Code.KIND_UNKNOWN_META.value}
    assert {issue.severity for issue in issues} == {"error", "warning"}
    assert [(issue.severity, issue.line) for issue in sorted(issues, key=lambda i: i.severity)] == [
        ("error", 1),
        ("warning", 4),
    ]


def test_an_undeclared_section_is_a_warning_unless_the_kind_allows_extras() -> None:
    doc = _meeting("\n# Junk\n\nprose\n")
    issues = check_kind(doc, MEETING)
    assert [issue.code for issue in issues] == [Code.KIND_UNKNOWN_SECTION.value]
    assert issues[0].severity == "warning" and issues[0].dataset == "Junk"
    permissive = DocumentKind("a", "A", meta=MEETING.meta, sections=MEETING.sections, extra_sections=True)
    assert check_kind(doc, permissive) == []


def test_a_disallowed_block_is_an_error() -> None:
    kind = DocumentKind("a", "A", sections=(SectionSpec("Notes", Shape.PROSE, blocks=("callout",)),))
    doc = _doc("# Notes\n\nMinutes.\n\n```timeline\n- 2026-01-01: started\n```\n")
    issues = check_kind(doc, kind)
    assert [issue.code for issue in issues] == [Code.KIND_UNKNOWN_BLOCK.value]
    assert "timeline" in issues[0].message


def test_a_version_from_the_future_warns_and_a_bad_version_is_kept_as_written() -> None:
    base = "> format: mdty\n> version: 1.1\n> committee: P\n"
    table = (
        "# Meeting\n\n| committee: str | date: date |\n| --- | --- |\n| P | 2026-01-05 |\n\n# Notes\n\nx\n"
    )
    ahead = _doc(base + "> kind_version: 9\n" + table)
    assert [issue.code for issue in check_kind(ahead, MEETING)] == [Code.KIND_VERSION_AHEAD.value]
    malformed = _doc(base + "> kind_version: soon\n" + table)
    assert _codes(check_kind(malformed, MEETING)) == {Code.META_KIND_VERSION.value}
    assert document_kind_version(malformed) is None and document_kind(malformed) is None


def test_engine_owned_sections_are_not_the_documents_business() -> None:
    provenance = "\n# mdty.provenance\n\n| ref: str |\n| --- |\n| bundle:x |\n"
    assert check_kind(_meeting(provenance), MEETING) == []


# ── through validation ─────────────────────────────────────────────────────


def test_validate_checks_the_declared_kind_and_warns_about_an_unknown_one() -> None:
    doc = _doc(
        "> kind: meeting\n> kind_version: 9\n# Meeting\n\n| committee: str | date: date |\n| --- | --- |\n| P | 2026-01-05 |\n\n# Notes\n\nx\n"
    )
    unknown = {issue.code for issue in validate(doc)}
    assert unknown == {Code.KIND_UNKNOWN.value}
    known = _codes(validate(doc, kinds={"meeting": MEETING}))
    assert {Code.KIND_VERSION_AHEAD.value, Code.KIND_UNKNOWN_META.value} <= known
    named = _codes(validate(doc, kind=MEETING))
    assert Code.KIND_VERSION_AHEAD.value in named
    assert Code.KIND_UNKNOWN.value not in named


def test_a_kind_can_be_named_for_a_document_that_declares_none() -> None:
    doc = _doc(
        "# Meeting\n\n| committee: str | date: date |\n| --- | --- |\n| P | 2026-01-05 |\n\n# Notes\n\nx\n"
    )
    assert validate(doc) == [] or all(i.code.startswith("mdty.meta") for i in validate(doc))
    assert Code.KIND_UNKNOWN_META.value in _codes(validate(doc, kind="meeting", kinds={"meeting": MEETING}))


# ── row binding ────────────────────────────────────────────────────────────


@dataclass
class Topic:
    key: str
    points: int | None


def test_records_binds_one_model_per_row() -> None:
    doc = _doc("# Topics\n\n| key: str | points: int? |\n| --- | --- |\n| a | 3 |\n| b |  |\n")
    assert doc.section("Topics").records(Topic) == [Topic("a", 3), Topic("b", None)]


def test_bind_reads_a_whole_document_and_names_what_is_missing() -> None:
    doc = _doc("# Topics\n\n| key: str | points: int? |\n| --- | --- |\n| a | 3 |\n")
    assert doc.bind({"Topics": Topic}) == {"Topics": [Topic("a", 3)]}
    with pytest.raises(MdtyError, match="no section 'Meeting'"):
        doc.bind({"Meeting": Topic})


def test_a_column_that_is_not_an_identifier_needs_a_rename() -> None:
    doc = _doc("# Topics\n\n| Key points: str |\n| --- |\n| a |\n")
    with pytest.raises(MdtyError, match="rename"):
        doc.section("Topics").records(Topic)
    assert doc.section("Topics").binding_fields(rename={"Key points": "key"}) == ("key",)


# ── the skeleton ───────────────────────────────────────────────────────────


def test_skeleton_prints_metadata_sections_and_typed_headers() -> None:
    text = kind_skeleton(MEETING)
    assert f"> {KIND_KEY}: meeting" in text and f"> {KIND_VERSION_KEY}: 2" in text
    assert "> committee: text" in text  # the placeholder a human replaces
    assert "# Meeting\n| committee: str | date: date |\n| --- | --- |" in text
    assert "# Notes" in text
    assert "# Topics\n| key: str | points: int |\n| --- | --- |" in text
    assert parse(text) is not None


def test_skeleton_notes_a_glob_section_instead_of_inventing_a_name() -> None:
    text = kind_skeleton(GENERIC)
    assert "<!-- *: one or more sections, any -->" in text
    assert kind_skeleton(GENERIC).endswith("\n")
