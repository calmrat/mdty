"""The 1.1 document layer: ordered sections, preserved prose, a lossless canonical form (SPEC §2.5, §9.2)."""

# ruff: noqa: RUF001 — this file's subject is the exotic Unicode separators (line/paragraph separator, NEL, VT, FF): they are data, not line breaks (§1.2).
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from bdutils_mdtyparse import (
    Prose,
    ProseKind,
    parse,
    to_jsonable,
    to_jsonable_document,
    validate,
    write_document,
)
from bdutils_mdtyparse.language.models import Block, Embed, Include

ROOT = Path(__file__).parent.parent
CORPUS = Path(__file__).parent / "corpus"
GOLDEN_INPUTS = sorted(
    path for path in CORPUS.iterdir() if path.suffix in (".mdty", ".md") and ".canonical." not in path.name
)
#: Everything that must stay a fixed point: the shipped examples, the fixtures and the new corpus.
EVERY_FILE = sorted(
    {
        *(p for p in (ROOT / "examples").rglob("*.mdty") if "_demo" not in p.parts),
        *(ROOT / "tests" / "fixtures").glob("*.mdty"),
        *GOLDEN_INPUTS,
    }
)


def _canonical(text: str) -> str:
    return write_document(parse(text))


# ── the golden corpus ─────────────────────────────────────────────────────


@pytest.mark.parametrize("path", [pytest.param(p, id=p.name) for p in GOLDEN_INPUTS])
def test_the_canonical_form_of_each_corpus_file_is_pinned(path: Path):
    golden = (CORPUS / f"{path.stem}.canonical.mdty").read_text(encoding="utf-8")
    assert _canonical(path.read_text(encoding="utf-8")) == golden


@pytest.mark.parametrize("path", [pytest.param(p, id=str(p.relative_to(ROOT))) for p in EVERY_FILE])
def test_mdty_to_mdty_is_lossless_and_a_fixed_point(path: Path):
    first = parse(path.read_text(encoding="utf-8"))
    written = write_document(first)
    second = parse(written)
    assert to_jsonable_document(second) == to_jsonable_document(first)  # lossless
    assert write_document(second) == written  # fixed point
    assert json.dumps(to_jsonable_document(first), default=str)  # the oracle is plain JSON


def test_every_one_point_zero_file_still_parses_to_the_same_data():
    """The 1.0 oracle: ``to_jsonable`` of every pre-1.1 file hashes as it did before the document layer."""
    expected = json.loads((CORPUS / "v1_oracle.json").read_text(encoding="utf-8"))
    actual = {}
    for relative in expected:
        data = json.dumps(
            to_jsonable(parse((ROOT / relative).read_text(encoding="utf-8"))),
            sort_keys=True,
            default=str,
            ensure_ascii=False,
        )
        actual[relative] = hashlib.sha256(data.encode()).hexdigest()
    assert actual == expected


# ── where prose goes ──────────────────────────────────────────────────────


def test_prose_is_kept_in_order_around_the_table():
    document = parse(
        "Preamble.\n\n# S\n\nBefore.\n\n| a: int |\n|---|\n| 1 |\n\nAfter.\n\n```timeline\nx: a\n```\n\nLast.\n"
    )
    assert [prose.source for prose in document.preamble] == ["Preamble."]
    section = document.datasets[0]
    content = section.content()
    assert [item.source for item in content.before_table if isinstance(item, Prose)] == ["Before."]
    assert [type(item) for item in content.after_table] == [Prose, Block, Prose]
    assert section.rows == [[1]]


def test_writing_puts_each_piece_back_where_it_was():
    text = "Preamble.\n\n# S\n\nBefore.\n\n| a: int |\n|---|\n| 1 |\n\nAfter.\n"
    assert _canonical(text) == text


def test_a_section_without_a_table_keeps_its_list_as_a_list():
    document = parse("# Notes\n\n- one\n- two\n\nAfter.\n")
    section = document.datasets[0]
    assert section.description == []
    assert [node.kind for prose in section.prose for node in prose.nodes] == [
        ProseKind.LIST,
        ProseKind.PARAGRAPH,
    ]


def test_bullets_before_a_table_are_its_description():
    document = parse("# T\n\n- first\n\nIntro.\n\n- second\n\n| a: int |\n|---|\n| 1 |\n")
    section = document.datasets[0]
    assert section.description == ["first", "second"]
    assert [item.source for item in section.content().before_table if isinstance(item, Prose)] == ["Intro."]


def test_bullets_after_the_table_stay_prose():
    section = parse("# T\n\n| a: int |\n|---|\n| 1 |\n\n- not a description\n").datasets[0]
    assert section.description == []
    assert [prose.source for prose in section.prose] == ["- not a description"]


def test_a_code_block_hides_its_lines_from_the_structure():
    text = "# T\n\n```python\n# not a section\n- not a bullet\n| a: int |\n```\n\n| b: int |\n|---|\n| 2 |\n"
    document = parse(text)
    assert [ds.name for ds in document.datasets] == ["T"]
    assert document.datasets[0].description == []
    assert document.datasets[0].column("b") is not None


def test_a_pipe_table_without_types_is_prose_and_one_with_types_is_data():
    untyped = parse("# T\n\n| name | role |\n|---|---|\n| a | b |\n").datasets[0]
    assert untyped.columns == []
    assert [node.kind for prose in untyped.prose for node in prose.nodes] == [ProseKind.TABLE]
    typed = parse("# T\n\n| name: str | role: str |\n|---|---|\n| a | b |\n").datasets[0]
    assert [c.name for c in typed.columns] == ["name", "role"]
    # a table after other content is prose even with a colon-free header (rows do not resume it)
    later = parse("# T\n\n| a: int |\n|---|\n| 1 |\n\nBreak.\n\n| x | y |\n|---|---|\n| 1 | 2 |\n").datasets[
        0
    ]
    assert later.rows == [[1]]
    assert [node.kind for prose in later.prose for node in prose.nodes] == [
        ProseKind.PARAGRAPH,
        ProseKind.TABLE,
    ]


def test_a_template_section_keeps_bare_column_names_typed():
    text = "```template(base)\nid: int\n```\n\n> template: base\n\n# T\n\n| id |\n|---|\n| 1 |\n"
    assert parse(text).datasets[0].rows == [[1]]


def test_metadata_with_no_section_after_it_is_not_lost():
    document = parse("# S\n\nText.\n\n> note: trailing\n")
    assert [prose.source for prose in document.datasets[0].prose] == ["Text.\n\n> note: trailing"]
    only_meta = parse("---\ntitle: Alone\n---\nJust prose.\n")
    assert only_meta.datasets == []
    assert only_meta.meta.title == "Alone"
    assert write_document(only_meta) == "> title: Alone\n\nJust prose.\n"


def test_a_document_that_is_only_prose_round_trips():
    text = "Hello.\n\n## Part\n\n- a\n- b\n"
    document = parse(text)
    assert document.datasets == [] and len(document.preamble) == 1
    assert write_document(document) == text


def test_comments_are_not_prose():
    document = parse("# S\n\nOne.\n%% gone\n<!-- gone too -->\nTwo.\n")
    assert [prose.source for prose in document.datasets[0].prose] == ["One.\nTwo."]


def test_a_description_and_a_prose_run_do_not_swallow_each_others_line_numbers():
    section = parse("# S\n\nOne.\n%% comment\nTwo.\n\nThree.\n").datasets[0]
    node = section.prose[0].nodes[0]
    assert (node.line, node.end_line) == (3, 5)  # the comment between the lines is not content
    assert section.line == 1 and section.end_line == 7


# ── the 1.0 rule survives behind an explicit version ──────────────────────


def test_an_explicit_one_point_zero_keeps_the_old_fence_and_description_rules():
    document = parse(
        "> format: mdty\n> version: 1.0\n\n# S\n\nProse.\n\n- late description\n\n| a: int |\n|---|\n| 1 |\n\n```nosuchblock\nk: v\n```\n"
    )
    section = document.datasets[0]
    assert section.description == ["late description"]
    assert [block.type for block in section.blocks] == ["nosuchblock"]
    assert [issue.code for issue in validate(document)] == ["mdty.block.type"]


def test_without_a_version_a_fence_is_structure_only_when_registered():
    section = parse("# S\n\n```nosuchblock\nk: v\n```\n\n```timeline\nx: y\n```\n").datasets[0]
    assert [block.type for block in section.blocks] == ["timeline"]
    assert any("nosuchblock" in prose.source for prose in section.prose)


def test_registered_ids_can_be_passed_in():
    assert [b.type for b in parse("# S\n\n```acme\nk: v\n```\n", blocks={"acme"}).datasets[0].blocks] == [
        "acme"
    ]
    assert parse("# S\n\n```acme\nk: v\n```\n", blocks=set()).datasets[0].blocks == []


# ── fences ────────────────────────────────────────────────────────────────


def test_a_bare_code_fence_in_a_markdown_file_does_not_raise():
    document = parse("# Doc\n\n```\necho hi\n# comment\n```\n")
    assert [ds.name for ds in document.datasets] == ["Doc"]
    assert document.datasets[0].prose[0].nodes[0].kind is ProseKind.CODE


def test_an_unclosed_prose_fence_runs_to_the_end_and_says_so():
    document = parse("# S\n\n```\nnever closed\n# still code\n")
    assert [d.name for d in document.datasets] == ["S"]
    assert [issue.code for issue in validate(document)] == ["mdty.fence.unclosed"]


def test_an_unregistered_dotted_id_gets_an_info_finding():
    issues = validate(parse("# S\n\n```acme.pricing\nk: v\n```\n"))
    assert [(i.severity, i.code) for i in issues] == [("info", "mdty.fence.unregistered_block")]


def test_includes_are_structure_and_round_trip():
    text = (
        "# S\n\n```include(bundle:base@>=1,<2/units/header, only=Slots|Parts, as=Header)\nnote: pinned\n```\n"
    )
    include = parse(text).datasets[0].includes[0]
    assert (include.ref, include.only, include.as_name, include.binds) == (
        "bundle:base@>=1,<2/units/header",
        ("Slots", "Parts"),
        "Header",
        {"note": "pinned"},
    )
    assert isinstance(include, Include)
    assert _canonical(text) == text


def test_an_embed_keeps_its_place_between_prose():
    section = parse("# S\n\nA.\n\n```embed(md)\nbody\n```\n\nB.\n").datasets[0]
    assert [type(item).__name__ for item in section.content()] == ["Prose", "Embed", "Prose"]
    assert isinstance(section.embeds[0], Embed)


# ── line endings ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("newline", ["\r\n", "\r"])
def test_crlf_and_lone_cr_read_the_same_document(newline: str):
    lf = "# S\n\nOne.\nTwo.\n\n| a: str |\n|---|\n| x\\ny |\n\n```embed(md)\nline 1\nline 2\n```\n"
    assert to_jsonable_document(parse(lf.replace("\n", newline))) == to_jsonable_document(parse(lf))


def test_a_mix_of_line_endings_is_one_document():
    mixed = "# S\r\n\rOne.\n\r\n| a: int |\r|---|\n| 1 |\r\n"
    assert parse(mixed).datasets[0].rows == [[1]]


def test_unicode_line_separators_stay_inside_their_line():
    section = parse("# S\n\nOne still one and one\x85\n").datasets[0]
    assert section.prose[0].source == "One still one and one\x85"
    assert _canonical("# S\n\nOne x\n") == "# S\n\nOne x\n"


# ── documents built in memory ─────────────────────────────────────────────


def test_a_section_built_in_memory_writes_its_blocks_and_embeds_in_a_stable_order():
    from bdutils_mdtyparse.language.models import Dataset, Document

    section = Dataset(name="S", embeds=[Embed(syntax="md", content="x", source="fence")])
    section.blocks.append(Block(type="timeline", properties={"x": "a"}))
    text = write_document(Document(datasets=[section]))
    assert text.index("```timeline") < text.index("```embed(md)")  # blocks, then embeds, as before
    assert write_document(parse(text)) == text


def test_an_item_removed_from_blocks_is_not_written():
    document = parse("# S\n\n```timeline\nx: a\n```\n")
    document.datasets[0].blocks.clear()
    assert "timeline" not in write_document(document)
