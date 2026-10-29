"""Tests for the TMD lexer — row splitting, escaping, separators."""

from __future__ import annotations

import pytest

from bdutils_mdtyparse.exceptions import MdtyParseError
from bdutils_mdtyparse.language.lexer import (
    count_unescaped_backticks,
    is_separator_row,
    is_table_row,
    join_multiline_row,
    split_row,
    unescape,
)


def test_split_row_basic():
    assert split_row("| a | b | c |") == [" a ", " b ", " c "]


def test_split_row_escaped_pipe():
    assert split_row("| a\\|b | c |") == [" a\\|b ", " c "]


def test_split_row_not_a_row():
    with pytest.raises(MdtyParseError):
        split_row("not a table")


def test_unescape_pipe():
    assert unescape("a\\|b") == "a|b"


def test_unescape_backslash():
    assert unescape("a\\\\b") == "a\\b"


def test_unescape_backtick():
    assert unescape("a\\`b") == "a`b"


def test_unescape_newline():
    assert unescape("a\\nb") == "a\nb"


def test_unescape_unknown_kept():
    assert unescape("a\\xb") == "a\\xb"


def test_is_separator_row():
    assert is_separator_row("|---|---|")
    assert is_separator_row("|:---|:---:|")
    assert not is_separator_row("| a | b |")


def test_is_table_row():
    assert is_table_row("| a | b |")
    assert not is_table_row("plain text")


def test_count_unescaped_backticks():
    assert count_unescaped_backticks("`a`") == 2
    assert count_unescaped_backticks("\\`a") == 0


def test_join_multiline_row():
    lines = ["| a | `line one", "line two` |", "| b | c |"]
    joined, consumed = join_multiline_row(lines, 0)
    assert consumed == 2
    assert "line one\nline two" in joined


def test_join_multiline_row_unclosed():
    lines = ["| a | `unclosed"]
    with pytest.raises(MdtyParseError):
        join_multiline_row(lines, 0)
