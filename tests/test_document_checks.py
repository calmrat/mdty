"""Ids, links, includes, reserved datasets and document keys — what validation says about the document layer."""

from __future__ import annotations

import hashlib

import pytest

from bdutils_mdtyparse import DocMeta, parse, validate
from bdutils_mdtyparse.language.reserved import RESERVED, reserved_dataset

BLOB = "blob:" + hashlib.sha256(b"x").hexdigest()
FACT = "urn:osslc:fact:abc123"
PERSON = "urn:osslc:person:def456"


def codes(text: str, **options) -> list[str]:
    return [issue.code for issue in validate(parse(text), **options) if issue.code]


# ── what a reader is told, and the outline (LC-P5) ────────────────────────


def test_a_link_with_no_text_warns_and_a_named_one_does_not():
    assert codes("# T\n\nSee [](https://openssl.org/a) there.\n") == ["mdty.link.text_missing"]
    assert codes("# T\n\nSee [the agenda](https://openssl.org/a) there.\n") == []


def test_link_text_that_is_the_target_or_a_generic_phrase_is_a_note():
    assert codes("# T\n\nRead [here](https://openssl.org/a).\n") == ["mdty.link.text_weak"]
    assert codes("# T\n\nSee [https://openssl.org/a](https://openssl.org/a).\n") == ["mdty.link.text_weak"]


def test_an_autolink_is_never_a_weak_link_text():
    """``<https://x>`` says the URL because that is what it is: only written-out links are judged."""
    assert codes("# T\n\nSee <https://openssl.org/a> for the plan.\n") == []


def test_an_image_needs_alt_text_and_alt_text_that_names_a_file_is_a_warning():
    assert codes("# T\n\n![](https://openssl.org/a.png)\n") == ["mdty.figure.alt_missing"]
    assert codes("# T\n\n![shot.png](https://openssl.org/a.png)\n") == ["mdty.figure.alt_filename"]
    assert codes("# T\n\n![a chart of the 2026 budget](https://openssl.org/a.png)\n") == []


def test_heading_order_flags_a_skip_and_a_document_that_starts_below_the_title():
    assert codes("# T\n\n### Deep\n\nbody\n") == ["mdty.heading.order"]
    assert codes("## No title\n\nbody\n") == ["mdty.heading.order"]
    assert codes("# T\n\ntext\n\n## A\n\ntext\n\n### B\n\ntext\n\n# U\n\ntext\n") == []


def test_a_title_in_the_metadata_answers_for_the_first_heading():
    text = "> format: mdty\n> version: 1.0\n> title: T\n\n## Intro\n\ntext\n"
    assert codes(text) == []


# ── ids (D12) ─────────────────────────────────────────────────────────────


def test_a_section_id_is_the_slug_of_its_name_with_a_counter_for_collisions():
    document = parse("# Colour roles\n\n# Colour roles\n\n# Colour Roles!\n")
    assert [section.id for section in document.sections] == [
        "colour-roles",
        "colour-roles-2",
        "colour-roles-3",
    ]


def test_an_explicit_anchor_wins_and_a_derived_id_steps_aside():
    document = parse("# First\n\n> anchor: second\n\n# Second\n")
    assert [section.id for section in document.sections] == ["first", "second"]
    other = parse("# A\n\n> anchor: b\n\n# C\n\n## B\n")  # a heading whose slug is the taken explicit id
    assert other.sections[1].id == "b"
    assert other.sections[1].prose[0].nodes[0].id == "b-2"


def test_a_heading_id_is_its_slug_or_its_explicit_suffix():
    nodes = parse("# S\n\n## Plain title\n\n## Other {#chosen}\n").sections[0].prose[0].nodes
    assert [(node.title, node.id) for node in nodes] == [("Plain title", "plain-title"), ("Other", "chosen")]


def test_a_name_with_no_ascii_slug_falls_back_and_stays_unique():
    assert [s.id for s in parse("# 日本語\n\n# 中文\n").sections] == ["section", "section-2"]


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("# S\n\n## A {#dup}\n\n## B {#dup}\n", "mdty.id.duplicate"),
        ("# S\n\n## A {#Not Valid}\n", None),  # a space ends the id: the heading text is left alone
        ("# S\n\n## A {#9starts-with-digit}\n", "mdty.id.invalid"),
        ("> anchor: x\n\n# A\n\n> anchor: x\n\n# B\n", "mdty.id.duplicate"),
    ],
)
def test_bad_explicit_ids_are_reported_not_rewritten(text: str, code: str | None):
    found = [c for c in codes(text) if c != "mdty.meta.start"]
    assert (found or [None])[0] == code


# ── links in prose (§3.4) ─────────────────────────────────────────────────


#: ``(link target, the codes a document linking to it carries)``, one row each.
LINK_TARGETS: list[tuple[str, list[str]]] = [
    ("https://example.org/x", []),
    ("mailto:someone@example.org", []),
    ("tel:+10000000", []),
    ("/relative/path", []),
    ("javascript:alert(1)", ["mdty.link.scheme"]),
    ("JavaScript:alert(1)", ["mdty.link.scheme"]),
    ("data:text/html,<b>x</b>", ["mdty.link.scheme"]),
    ("file:///etc/passwd", ["mdty.link.scheme"]),
    ("gopher://example.org", ["mdty.link.scheme"]),
    (BLOB, []),
    ("blob:not-a-hash", ["mdty.link.blob"]),
    (PERSON, []),
    ("urn:broken", ["mdty.link.urn"]),
    (FACT, ["mdty.facts.missing"]),
    ("#nowhere", ["mdty.link.anchor"]),
    ("#s", []),
    ("doc:abc", []),
]


def test_a_link_is_checked_by_its_scheme():
    for target, expected in LINK_TARGETS:
        assert codes(f"# S\n\nsee [it]({target}) now\n") == expected, target


def test_a_link_in_code_is_text_not_a_link():
    assert codes("# S\n\n`[x](javascript:alert(1))`\n\n```\n[x](javascript:alert(1))\n```\n") == []


def test_an_image_target_is_checked_like_a_link():
    assert codes("# S\n\n![alt](javascript:alert(1))\n") == ["mdty.link.scheme"]


def test_a_host_can_register_more_schemes():
    assert codes("# S\n\n[x](acme:thing)\n") == ["mdty.link.scheme"]
    assert codes("# S\n\n[x](acme:thing)\n", link_schemes={"acme"}) == []


def test_a_fact_link_is_satisfied_by_a_row_in_the_facts_dataset():
    facts = f"\n# mdty.facts\n\n| urn: str [^urn:osslc:fact:.+$] | claim: str | source: str? | confidence: float? [0..1] |\n|---|---|---|---|\n| {FACT} | A claim | | 0.9 |\n"
    assert codes(f"# S\n\n[claim]({FACT})\n{facts}") == []


def test_an_overlong_link_target_is_refused():
    from bdutils_mdtyparse import UNTRUSTED_LIMITS

    target = "https://example.org/" + "a" * UNTRUSTED_LIMITS.link_chars
    assert codes(f"# S\n\n[x]({target})\n", limits=UNTRUSTED_LIMITS) == ["mdty.link.length"]


# ── includes (D13) ────────────────────────────────────────────────────────


def test_an_include_reference_must_have_a_scheme():
    assert codes("# S\n\n```include(no-scheme-here)\n```\n") == ["mdty.include.ref"]
    assert codes("# S\n\n```include(bundle:base@>=1,<2/units/header)\n```\n") == []


def test_include_policy_deny_refuses_includes():
    text = "> include_policy: deny\n\n# S\n\n```include(bundle:base)\n```\n"
    assert "mdty.include.denied" in codes(text)


@pytest.mark.parametrize(
    "info",
    ["include()", "include(a:b, only=)", "include(a:b, as=)", "include(a:b, only=X, only=Y)", "include"],
)
def test_a_malformed_include_is_a_parse_error(info: str):
    from bdutils_mdtyparse import MdtyParseError

    with pytest.raises(MdtyParseError):
        parse(f"# S\n\n```{info}\n```\n")


# ── reserved datasets (§5.4) ──────────────────────────────────────────────


def test_a_reserved_dataset_built_in_memory_writes_and_validates_clean():
    from bdutils_mdtyparse import write_document
    from bdutils_mdtyparse.language.models import Document

    section = reserved_dataset("mdty.provenance")
    section.rows.append(
        [1, "urn:osslc:person:abc", "created", __import__("datetime").datetime(2026, 1, 1), None, None, "x"]
    )
    text = write_document(Document(datasets=[section]))
    assert text.startswith("# mdty.provenance")
    assert validate(parse(text)) == []


@pytest.mark.parametrize("name", sorted(RESERVED))
def test_each_reserved_header_is_valid_as_declared(name: str):
    assert (
        validate(parse(f"# {name}\n\n{RESERVED[name].header}\n|{'---|' * len(RESERVED[name].columns)}\n"))
        == []
    )


def test_an_unknown_reserved_name_is_an_error():
    assert codes("# mdty.provenence\n") == ["mdty.reserved.unknown"]


def test_a_reserved_dataset_with_the_wrong_columns_is_an_error():
    assert codes("# mdty.mentions\n\n| urn: str | name: str |\n|---|---|\n| a | b |\n") == [
        "mdty.reserved.columns"
    ]


def test_a_mention_or_fact_must_be_a_platform_urn_of_the_right_kind():
    header = "| urn: str | handle: str | label: str |\n|---|---|---|\n"
    assert codes(f"# mdty.mentions\n\n{header}| {PERSON} | @a | A |\n") == []
    assert codes(f"# mdty.mentions\n\n{header}| {FACT} | @a | A |\n") == ["mdty.link.urn"]
    assert codes(f"# mdty.mentions\n\n{header}| not-a-urn | @a | A |\n") == ["mdty.link.urn"]


def test_provenance_actions_are_an_enum():
    header = RESERVED["mdty.provenance"].header
    row = "| 1 | actor | frobnicated | 2026-01-01T00:00:00Z | | | |"
    assert codes(f"# mdty.provenance\n\n{header}\n|---|---|---|---|---|---|---|\n{row}\n") == [
        "mdty.type.enum"
    ]


# ── document keys (§5.3) ──────────────────────────────────────────────────


def test_the_document_keys_are_a_typed_view_over_the_metadata():
    meta = parse(
        "---\nformat: mdty\nversion: 1.1\ntitle: T\nkind: report\nkind_version: 3\nlang: en-GB\nauthors: A, B\n"
        "created: 2026-10-05\ngenerator: osslc/1\nid: urn:osslc:mdty:x\nbase: doc:y\n---\n# S\n"
    ).meta
    assert meta == DocMeta(
        title="T",
        kind="report",
        kind_version=3,
        lang="en-GB",
        authors=("A", "B"),
        created="2026-10-05",
        generator="osslc/1",
        id="urn:osslc:mdty:x",
        base="doc:y",
    )
    assert meta.include_policy == "allow"
    assert parse("# S\n").meta == DocMeta()


@pytest.mark.parametrize(
    ("key", "value", "code"),
    [
        ("kind_version", "three", "mdty.meta.kind_version"),
        ("include_policy", "sometimes", "mdty.meta.include_policy"),
        ("created", "yesterday", "mdty.meta.timestamp"),
        ("updated", "2026-13-45", "mdty.meta.timestamp"),
        ("lang", "not a tag", "mdty.meta.lang"),
    ],
)
def test_a_document_key_that_does_not_fit_its_type_is_a_warning(key: str, value: str, code: str):
    assert codes(f"> format: mdty\n> version: 1.1\n> {key}: {value}\n\n# S\n") == [code]


def test_valid_document_keys_are_clean():
    text = "> format: mdty\n> version: 1.1\n> created: 2026-10-05T10:00:00Z\n> updated: 2026-10-06\n> lang: pt-BR\n\n# S\n"
    assert codes(text) == []
