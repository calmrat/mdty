"""Tests for the TMD document parser."""

from __future__ import annotations

from pathlib import Path

import pytest

from bdutils_mdtyparse.exceptions import MdtyFileError, MdtyParseError
from bdutils_mdtyparse.language.parser import parse, parse_file
from bdutils_mdtyparse.language.sentinels import MISSING

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_contacts_fixture():
    doc = parse_file(FIXTURES / "contacts.mdty")
    assert len(doc.datasets) == 1
    ds = doc.datasets[0]
    assert ds.name == "Contacts"
    assert [c.name for c in ds.columns] == ["id", "name", "email", "active", "tags"]
    assert len(ds.rows) == 2
    assert ds.rows[0][0] == 1
    assert ds.rows[0][1] == "Alice"
    assert ds.rows[1][2] is None  # null email
    assert ds.rows[1][4] == []  # empty array


def test_parse_metadata():
    doc = parse_file(FIXTURES / "contacts.mdty")
    meta = doc.datasets[0].metadata
    assert meta is not None
    assert meta.format == "mdty"
    assert meta.version == "1.0"
    assert meta.count == 2
    assert meta.required is True


def test_parse_multiple_datasets():
    doc = parse_file(FIXTURES / "relationships.mdty")
    assert [ds.name for ds in doc.datasets] == ["Organizations", "Contacts"]


def test_parse_nested():
    doc = parse_file(FIXTURES / "nested.mdty")
    ds = doc.datasets[0]
    assert ds.rows[0][1] == {"city": "NYC", "zip": "10001"}


def test_parse_inline_string():
    text = """# T

| a: str | b: int |
|--------|--------|
| x      | 1      |
"""
    doc = parse(text)
    assert doc.datasets[0].rows[0] == ["x", 1]


def test_parse_frontmatter():
    text = """---
format: mdty
version: 1.0
---

# T

| a: int |
|--------|
| 1      |
"""
    doc = parse(text)
    assert doc.datasets[0].metadata is not None
    assert doc.datasets[0].metadata.format == "mdty"


def test_parse_missing_required_cell_is_missing():
    text = """# T

| a: int? | b: str |
|---------|--------|
| 1       |        |
"""
    doc = parse(text)
    assert doc.datasets[0].rows[0][1] is MISSING


def test_parse_row_cell_mismatch():
    text = """# T

| a: int | b: int |
|--------|--------|
| 1      |
"""
    with pytest.raises(MdtyParseError):
        parse(text)


def test_parse_table_before_header():
    with pytest.raises(MdtyParseError):
        parse("| a: int |\n|--------|\n| 1 |\n")


def test_parse_unclosed_frontmatter():
    with pytest.raises(MdtyParseError):
        parse("---\nformat: mdty\n")


def test_parse_file_not_found():
    with pytest.raises(MdtyFileError, match="file not found"):
        parse_file(FIXTURES / "nope.mdty")


# ── Hardened rules (§1.2, §2, §4.6, §5.2, §8.3) ─────────────────────────────


def test_leading_bom_is_tolerated():
    doc = parse("\ufeff# T\n\n| a: int |\n|---|\n| 1 |\n")
    assert doc.datasets[0].name == "T"
    assert doc.datasets[0].rows == [[1]]


def test_leading_bom_does_not_hide_frontmatter():
    doc = parse("\ufeff---\nformat: mdty\nversion: 1.0\n---\n\n# T\n\n| a: int |\n|---|\n| 1 |\n")
    meta = doc.datasets[0].metadata
    assert meta is not None
    assert meta.format == "mdty"


def test_a_row_that_is_not_closed_with_a_pipe_is_a_parse_error():
    # `| x | y` (no trailing pipe) used to drop its last cell silently (§4.6).
    with pytest.raises(MdtyParseError, match="closed with"):
        parse("# T\n\n| a: str | b: str |\n|---|---|\n| x | y\n")


def test_an_escaped_trailing_pipe_does_not_close_a_row():
    with pytest.raises(MdtyParseError, match="closed with"):
        parse("# T\n\n| a: str |\n|---|\n| x \\|\n")


def test_a_separator_row_is_only_a_separator_after_the_header():
    doc = parse("# T\n\n| a: str |\n|---|\n| x |\n| --- |\n")
    assert doc.datasets[0].rows == [["x"], ["---"]]


def test_the_separator_row_is_optional_input():
    doc = parse("# T\n\n| a: int |\n| 1 |\n")
    assert doc.datasets[0].rows == [[1]]


def test_duplicate_column_names_are_rejected():
    with pytest.raises(MdtyParseError, match="duplicate column"):
        parse("# T\n\n| a: int | a: str |\n|---|---|\n| 1 | x |\n")


def test_a_prose_blockquote_line_is_not_metadata():
    doc = parse(
        "> a quote from the report\n> format: mdty\n> version: 1.0\n\n# T\n\n| a: int |\n|---|\n| 1 |\n"
    )
    meta = doc.datasets[0].metadata
    assert meta is not None
    assert meta.extra == {}


def test_frontmatter_and_a_blockquote_merge():
    doc = parse(
        "---\nformat: mdty\nversion: 1.0\n---\n\n> description: from the blockquote\n\n"
        "# T\n\n| a: int |\n|---|\n| 1 |\n"
    )
    meta = doc.datasets[0].metadata
    assert meta is not None
    assert (meta.format, meta.version) == ("mdty", "1.0")  # frontmatter keys survive
    assert meta.description == "from the blockquote"


def test_frontmatter_that_is_not_key_value_is_ignored():
    doc = parse("---\nformat: mdty\nversion: 1.0\nlist:\n  - a\n---\n\n# T\n\n| a: int |\n|---|\n| 1 |\n")
    meta = doc.datasets[0].metadata
    assert meta is not None
    assert meta.format == "mdty"
