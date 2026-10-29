"""Fence lengths and line splitting — a payload can never close its own fence (§10.5, §1.2)."""

# ruff: noqa: RUF001 — this file's subject is the exotic Unicode separators (line/paragraph separator, NEL, VT, FF): they are data, not line breaks (§1.2).
from __future__ import annotations

import pytest

from bdutils_mdtyparse import parse, write_document
from bdutils_mdtyparse.language.lexer import (
    closes_code_fence,
    code_fence_open,
    count_line_breaks,
    fence_for,
    fence_head,
    split_lines,
)

PAYLOADS = [
    "plain",
    "```",
    "````",
    "line\n```\nmore",
    "  ```  ",  # padding does not stop a line from closing a fence
    "```python\nx = 1\n```",
    "`````\n````\n```",
]


@pytest.mark.parametrize("payload", PAYLOADS)
def test_an_embed_payload_with_a_backtick_only_line_round_trips(payload: str):
    text = f"# T\n\n```embed(md)\n{payload}\n```\n"
    if "`" in payload:
        # authors cannot write these with a short fence; the writer picks the length
        document = parse("# T\n\n`````````embed(md)\n" + payload + "\n`````````\n")
    else:
        document = parse(text)
    written = write_document(document)
    again = parse(written)
    assert again.datasets[0].embeds[0].content == payload
    assert write_document(again) == written


def test_the_fence_is_one_longer_than_the_longest_backtick_only_line():
    assert fence_for("no fences here") == "```"
    assert fence_for("```") == "````"
    assert fence_for("a\n`````\nb") == "``````"
    assert fence_for("inline ``` is not a whole line") == "```"


def test_the_written_opener_matches_its_closer():
    document = parse("# T\n\n`````embed(txt)\n```\n`````\n")
    written = write_document(document)
    assert "````embed(txt)\n```\n````" in written


@pytest.mark.parametrize(
    ("text", "lines"),
    [
        ("a\nb\n", ["a", "b"]),
        ("a\r\nb\r\n", ["a", "b"]),
        ("a\rb\r", ["a", "b"]),
        ("a\r\n\rb\n\r\n", ["a", "", "b", ""]),
        ("", []),
        ("\n", [""]),
        # VT, FF, NEL, LS, PS, FS/GS/RS are data, not line breaks (§1.2)
        ("a\x0bb\x0cc\x85d e f\x1cg", ["a\x0bb\x0cc\x85d e f\x1cg"]),
    ],
)
def test_lines_break_on_lf_crlf_and_lone_cr_only(text: str, lines: list[str]):
    assert split_lines(text) == lines


def test_line_break_count_matches_the_split():
    for text in ("a\r\nb\rc\nd", "\r\n\r\n", "x", ""):
        breaks = count_line_breaks(text)
        assert breaks == len(text.replace("\r\n", "\n").replace("\r", "\n").split("\n")) - 1


def test_a_cell_keeps_unicode_line_separators():
    document = parse("# T\n\n| a: str |\n|---|\n| x y\x0bz |\n")
    assert document.datasets[0].rows == [["x y\x0bz"]]


def test_only_an_exact_identifier_is_reserved():
    assert fence_head("embed(svg)") == "embed"
    assert fence_head("embedded-note") == "embedded-note"
    assert fence_head("templates-gallery") == "templates-gallery"
    assert fence_head("  python  ") == "python"
    assert fence_head("") == ""


def test_code_fences_close_on_their_own_character_only():
    assert code_fence_open("~~~ sh") == ("~", 3, "sh")
    assert code_fence_open("````md") == ("`", 4, "md")
    assert code_fence_open("``` a`b") is None  # a backtick fence's info may not contain a backtick
    assert closes_code_fence("```", "`", 3) and closes_code_fence("`````", "`", 3)
    assert not closes_code_fence("``", "`", 3)
    assert not closes_code_fence("~~~", "`", 3)
