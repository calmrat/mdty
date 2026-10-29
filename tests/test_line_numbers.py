"""Source positions on parse errors and validation issues (additive: messages never change)."""

import copy
import pickle

import pytest

from bdutils_mdtyparse import MdtyParseError, MdtyTypeError, parse, to_jsonable, validate
from bdutils_mdtyparse.language.lexer import position_in, split_row, split_row_spans
from bdutils_mdtyparse.language.models import Column, Dataset, Document
from bdutils_mdtyparse.language.types import ScalarType, TypeSpec
from bdutils_mdtyparse.validate import Issue

HEADER = "> format: mdty\n> version: 1.0\n\n"


def _error(text: str) -> MdtyParseError | MdtyTypeError:
    with pytest.raises((MdtyParseError, MdtyTypeError)) as info:
        parse(text)
    return info.value


def _issues(text: str) -> list[Issue]:
    return validate(parse(text))


def _one(issues: list[Issue], fragment: str) -> Issue:
    found = [i for i in issues if fragment in i.message]
    assert len(found) == 1, [i.message for i in issues]
    return found[0]


# ── parse errors ───────────────────────────────────────────────────────────


def test_bad_cell_literal_names_its_line_and_column():
    exc = _error("# T\n\n| a: int | b: int |\n|---|---|\n| 1 | 2 |\n| 3 |   xyz |\n")
    assert isinstance(exc, MdtyTypeError)
    assert (exc.line, exc.column) == (6, 9)  # the 'x' of xyz, not the padding before it
    assert "invalid int literal 'xyz'" in str(exc)


def test_indented_row_counts_the_indentation_in_the_column():
    exc = _error("# T\n| a: int |\n|---|\n   | xyz |\n")
    assert (exc.line, exc.column) == (4, 6)


def test_cell_after_a_multiline_cell_is_located_on_the_later_line():
    text = "# T\n| a: str | b: int |\n|---|---|\n| `first\nsecond` | xyz |\n"
    exc = _error(text)
    assert (exc.line, exc.column) == (5, 11)


def test_wrong_cell_count_is_located_at_the_row():
    exc = _error("# T\n| a: int | b: int |\n|---|---|\n| 1 | 2 |\n| 1 | 2 | 3 |\n")
    assert isinstance(exc, MdtyParseError)
    assert exc.line == 5
    assert str(exc) == "dataset 'T', row 2: 3 cells, expected 2"


def test_unclosed_backtick_cell_points_at_the_row_that_opened_it():
    exc = _error("# T\n| a: str |\n|---|\n| `x\n")
    assert exc.line == 4


def test_unframed_row_is_located():
    exc = _error("# T\n| a: int | b: int |\n|---|---|\n| 1 | 2\n")
    assert exc.line == 4


def test_header_cell_errors_point_at_the_cell():
    exc = _error("# T\n\n| a: int | b: nosuchtype |\n|---|---|\n")
    assert isinstance(exc, MdtyTypeError)
    assert (exc.line, exc.column) == (3, 12)


def test_header_without_colon_and_duplicate_column_are_located():
    missing = _error("# T\n| a: int | b |\n|---|---|\n")
    assert (missing.line, missing.column) == (2, 12)
    duplicate = _error("# T\n| a: int | a: int |\n|---|---|\n")
    assert (duplicate.line, duplicate.column) == (2, 12)


def test_malformed_metadata_annotation_points_at_its_own_line_not_the_dataset():
    exc = _error("> format: mdty\n> version: 1.0\n> @ui.\n\n# T\n| a: int |\n|---|\n")
    assert isinstance(exc, MdtyParseError)
    assert exc.line == 3


def test_malformed_frontmatter_annotation_points_at_its_own_line():
    exc = _error("---\nformat: mdty\nversion: 1.0\n@ui.\n---\n# T\n")
    assert exc.line == 4


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("> version: 1.0\n# T\n```\nx\n```\n", 3),  # fence without a type (the 1.0 rule)
        ("# T\n```timeline\nx: year\n", 2),  # unclosed fence
        ("# T\n\n<!-- never closed\n| a: int |\n", 3),  # unclosed HTML comment
        ("---\nformat: mdty\n# T\n", 1),  # unclosed frontmatter
        ("```timeline\nk: v\n```\n", 1),  # fenced content before any dataset
        ("| a: int |\n|---|\n", 1),  # table row before any dataset
    ],
)
def test_structural_errors_carry_the_line_that_opened_them(text, line):
    assert _error(text).line == line


def test_block_property_errors_point_at_the_property_line():
    bad = _error("# T\n```timeline\nx: year\n\nnot a property\n```\n")
    assert (bad.line, str(bad)) == (5, "block 'timeline': expected 'key: value', got 'not a property'")
    duplicate = _error("# T\n```timeline\nx: year\n%% comment\nx: other\n```\n")
    assert duplicate.line == 5


def test_unclosed_comment_inside_a_block_points_at_its_opening_line():
    exc = _error("# T\n```timeline\nx: year\n<!-- open\ny: z\n```\n")
    assert exc.line == 4


def test_template_errors_point_at_the_definition_line():
    text = "```template(base)\n# comment\nid: int\nname: nosuchtype\n```\n"
    exc = _error(text)
    assert isinstance(exc, MdtyTypeError)
    assert exc.line == 4
    bare = _error("```template(base)\nid: int\nmissing\n```\n")
    assert (bare.line, "is not defined" in str(bare)) == (3, True)


def test_unknown_template_points_at_the_template_metadata_line():
    exc = _error("> format: mdty\n> version: 1.0\n> template: nope\n\n# T\n| a |\n|---|\n")
    assert exc.line == 3


def test_a_byte_order_mark_does_not_shift_lines():
    exc = _error("﻿# T\n| a: int |\n|---|\n| xyz |\n")
    assert (exc.line, exc.column) == (4, 3)


def test_messages_are_exactly_what_they_were():
    exc = _error("# T\n| a: int |\n|---|\n| xyz |\n")
    assert str(exc) == "invalid int literal 'xyz': invalid literal for int() with base 10: 'xyz'"
    assert str(_error("# T\n```timeline\nx: year\n")) == "unclosed content 'timeline' — no closing fence"


def test_exceptions_stay_constructible_without_a_position_and_survive_copy_and_pickle():
    bare = MdtyParseError("plain")
    assert (str(bare), bare.line, bare.column) == ("plain", None, None)
    located = MdtyTypeError("typed", line=4, column=9)
    for clone in (copy.copy(located), pickle.loads(pickle.dumps(located))):
        assert (str(clone), clone.line, clone.column) == ("typed", 4, 9)


def test_locate_keeps_the_innermost_position():
    exc = MdtyParseError("x", line=7, column=2).locate(1, 1)
    assert (exc.line, exc.column) == (7, 2)
    assert MdtyParseError("x").locate(3).line == 3


# ── lexer helpers ──────────────────────────────────────────────────────────


def test_split_row_spans_is_split_row_plus_offsets():
    row = "  | a | b\\|c |   |  "
    assert [raw for raw, _ in split_row_spans(row)] == split_row(row)
    assert [offset for _, offset in split_row_spans(row)] == [4, 8, 14]  # a blank cell: where it starts


def test_position_in_counts_lines_and_columns_across_joined_rows():
    text = "ab\ncde\nf"
    assert position_in(text, 0, 10) == (10, 1)
    assert position_in(text, 4, 10) == (11, 2)
    assert position_in(text, 7, 10) == (12, 1)


# ── validation issues ──────────────────────────────────────────────────────

UNITS = (
    HEADER
    + "# Items\n"  # line 4
    + "- described\n"  # 5
    + "\n"  # 6
    + "| id: int [1..9] | kind: enum(a\\|b) | code: str [^[A-Z]+$] | owner: str? -> People.name |\n"  # 7
    + "|---|---|---|---|\n"  # 8
    + "| 1 | a | ABC | Ann |\n"  # 9
    + "| 20 | c | abc | Zed |\n"  # 10
    + "|  | a | ABC |  |\n"  # 11
    + "\n"
    + "# People\n"  # 13
    + "| name: str |\n"
    + "|---|\n"
    + "| Ann |\n"
)


def test_cell_issues_carry_the_cell_position():
    issues = _issues(UNITS)
    out_of_range = _one(issues, "out of range")
    assert (out_of_range.line, out_of_range.col) == (10, 3)
    bad_enum = _one(issues, "not in enum")
    assert (bad_enum.line, bad_enum.col) == (10, 8)
    bad_regex = _one(issues, "does not match")
    assert (bad_regex.line, bad_regex.col) == (10, 12)
    required = _one(issues, "empty cell in required column")
    assert (required.line, required.col) == (11, 2)  # a blank cell: right after its pipe
    fk = _one(issues, "not found in People.name")
    assert (fk.line, fk.col) == (10, 18)
    # The existing fields keep their meaning: the column NAME and the 0-based data row.
    assert (out_of_range.column, out_of_range.row, out_of_range.dataset) == ("id", 1, "Items")


def test_dataset_level_issues_carry_the_line_of_what_they_are_about():
    text = (
        "> format: mdty\n> version: 9.9\n> theme: nosuchtheme\n> count: 3\n"  # 1-4
        "\n# T\n| a: int |\n|---|\n| 1 |\n"
    )
    issues = _issues(text)
    assert _one(issues, "unsupported version").line == 2
    assert _one(issues, "unknown theme").line == 3
    assert _one(issues, "metadata count").line == 4
    assert all(i.col is None for i in issues)


def test_file_start_warning_points_at_the_metadata_blockquote():
    text = "\n> description: only this\n\n# T\n| a: int |\n|---|\n| 1 |\n"
    assert _one(_issues(text), "should start with 'format'").line == 2


def test_duplicate_dataset_points_at_the_second_header():
    text = HEADER + "# T\n| a: int |\n|---|\n| 1 |\n\n# T\n| a: int |\n|---|\n| 1 |\n"
    assert _one(_issues(text), "duplicate dataset name").line == 9


def test_blocks_point_at_the_property_or_the_fence():
    text = (
        HEADER
        + "# T\n| a: int |\n|---|\n| 1 |\n\n"
        + "```timeline\nx: nope\nbogus: 1\n```\n\n"  # fence on line 9
        + "```nosuchblock\nk: v\n```\n\n"  # line 14
        + "```timeline\n%% x is absent\nmarker: a\n```\n"  # line 18
    )
    issues = _issues(text)
    assert _one(issues, "unknown property 'bogus'").line == 11
    assert _one(issues, "unknown block type").line == 14
    assert _one(issues, "missing required property").line == 18  # the fence: the property is absent
    assert _one(issues, "no such column 'nope'").line == 10  # the property naming a column that is not there


def test_annotation_issues_point_at_the_annotation_or_the_header_cell():
    text = (
        "> format: mdty\n> version: 1.0\n> @nope.concept\n\n"  # 3: dataset annotation
        "# T\n"
        "| a: int @also.unknown | b: int |\n"  # 6: column annotation
        "|---|---|\n| 1 | 2 |\n"
    )
    issues = _issues(text)
    dataset_level = _one(issues, "[dataset] unknown concept @nope.concept")
    assert (dataset_level.line, dataset_level.col) == (3, None)
    column_level = _one(issues, "[column] unknown concept @also.unknown")
    assert (column_level.line, column_level.col, column_level.column) == (6, 3, "a")


def test_column_level_issues_point_at_the_header_cell():
    text = HEADER + "# T\n| a: str [(] | b: int -> Missing.id |\n|---|---|\n| x | 1 |\n"
    issues = _issues(text)
    regex = _one(issues, "invalid regex constraint")
    assert (regex.line, regex.col, regex.row) == (5, 3, None)
    assert _one(issues, "foreign key target 'Missing' not found").col == 16


def test_fenced_embed_issue_points_at_its_fence():
    text = HEADER + "# T\n| a: int |\n|---|\n| 1 |\n\n```embed(nosuchsyntax)\npayload\n```\n"
    assert _one(_issues(text), "unknown syntax 'nosuchsyntax'").line == 9


def test_inline_embed_issue_points_at_its_cell():
    text = HEADER + "# T\n| a: embed(nosuchsyntax) |\n|---|\n| payload |\n"
    issue = _one(_issues(text), "unknown syntax")
    assert (issue.line, issue.col) == (7, 3)


def test_template_merge_notes_point_at_the_redeclaring_cell():
    text = (
        "```template(base, merge=error)\nid: int\n```\n\n"
        "> template: base\n\n"
        "# T\n| id: int | other: str |\n|---|---|\n| 1 | x |\n"
    )
    issue = _one(_issues(text), "redeclared")
    assert (issue.severity, issue.line) == ("error", 8)


def test_a_document_built_in_memory_has_no_positions():
    doc = Document(
        datasets=[
            Dataset(
                name="T",
                columns=[Column(name="a", type_spec=TypeSpec(scalar=ScalarType.INT))],
                rows=[["x"]],
            )
        ]
    )
    doc.datasets[0].rows[0][0] = None  # null in a required column
    (issue,) = validate(doc)
    assert (issue.line, issue.col) == (None, None)


def test_every_parsed_cell_has_a_position():
    doc = parse(UNITS)
    for dataset in doc.datasets:
        assert len(dataset.row_positions) == len(dataset.rows)
        for row, positions in zip(dataset.rows, dataset.row_positions, strict=True):
            assert len(positions) == len(row)
    assert doc.datasets[0].cell_position(1, 0) == (10, 3)
    assert doc.datasets[0].cell_position(99, 0) is None
    assert [c.line for c in doc.datasets[0].columns] == [7, 7, 7, 7]


def test_positions_do_not_take_part_in_equality_or_serialisation():
    a = validate(parse(HEADER + "# T\n| a: int [1..2] |\n|---|\n| 5 |\n"))
    b = validate(parse(HEADER + "\n\n# T\n| a: int [1..2] |\n|---|\n| 5 |\n"))
    assert a == b
    assert a[0].line != b[0].line
    assert a[0].to_jsonable() == {
        "severity": "error",
        "code": "mdty.type.range",
        "dataset": "T",
        "column": "a",
        "row": 0,
        "line": 7,
        "col": 3,
        "end_line": None,
        "end_col": None,
        "source": None,
        "message": "[T] row 1, a: 5 out of range [1.0..2.0]",
    }
    assert Issue("error", "T", "a", 0, "m") == Issue("error", "T", "a", 0, "m", 3, 4)


def test_document_json_never_carries_a_position():
    doc = parse(UNITS + "\n```timeline\nx: id\n```\n")

    def keys(node: object) -> set[str]:
        if isinstance(node, dict):
            return set(node) | {k for v in node.values() for k in keys(v)}
        if isinstance(node, list):
            return {k for v in node for k in keys(v)}
        return set()

    assert not keys(to_jsonable(doc)) & {
        "line",
        "col",
        "column_no",
        "row_positions",
        "property_lines",
        "key_lines",
    }
    assert set(to_jsonable(doc)[0]) == {
        "name",
        "description",
        "metadata",
        "template",
        "annotations",
        "blocks",
        "embeds",
        "columns",
        "rows",
    }
