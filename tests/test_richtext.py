"""Tests for the rich-text inline subset."""

from __future__ import annotations

from bdutils_mdtyparse.language.richtext import Run, RunKind, is_safe_href, parse_inline, to_html, to_plain


def test_plain_text_is_one_run():
    assert parse_inline("hello world") == [Run(RunKind.TEXT, "hello world")]


def test_all_markers():
    runs = parse_inline("a **b** c *d* `e` [f](https://g.h)")
    assert [(r.kind, r.text) for r in runs] == [
        (RunKind.TEXT, "a "),
        (RunKind.STRONG, "b"),
        (RunKind.TEXT, " c "),
        (RunKind.EMPHASIS, "d"),
        (RunKind.TEXT, " "),
        (RunKind.CODE, "e"),
        (RunKind.TEXT, " "),
        (RunKind.LINK, "f"),
    ]
    assert runs[-1].href == "https://g.h"


def test_markers_inside_words_stay_literal():
    assert parse_inline("2*3*4") == [Run(RunKind.TEXT, "2*3*4")]


def test_unterminated_markers_stay_literal():
    assert to_plain("**open") == "**open"
    assert to_plain("`open") == "`open"


def test_html_is_escaped():
    assert to_html("a < b & c") == "a &lt; b &amp; c"
    assert to_html("**<b>**") == "<strong>&lt;b&gt;</strong>"


def test_unsafe_link_scheme_stays_text():
    assert "<a" not in to_html("[click](javascript:alert(1))")
    assert "[click](javascript:alert(1))" in to_html("[click](javascript:alert(1))")
    assert is_safe_href("mailto:a@b.com")
    assert not is_safe_href("data:text/html,x")


def test_safe_link_gets_rel():
    html = to_html("[docs](https://example.com/x)")
    assert html == '<a href="https://example.com/x" rel="noopener noreferrer">docs</a>'


def test_to_plain_strips_markers():
    assert to_plain("**x** and `y`") == "x and y"
