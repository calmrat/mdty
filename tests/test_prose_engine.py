"""The prose engine: the supported subset, raw-HTML escaping, scheme policy, limits, determinism.

Moved here with the engine (plan §43 MD-P2): these are mdtyparse's tests now, and docsparse's
``HTMLKIT_VERSION``-pinned goldens stay the guard that the move changed no output byte.
"""

from dataclasses import replace

import pytest

from bdutils_mdtyparse.codes import Code
from bdutils_mdtyparse.exceptions import LimitError, MdtyError, MdtyParseError
from bdutils_mdtyparse.language.limits import UNTRUSTED_LIMITS
from bdutils_mdtyparse.prose import ImageMode, ProseOptions, SoftBreak, to_html, wrap_document


def render(source: str, **options: object) -> str:
    return to_html(source, options=ProseOptions(**options)).html  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("Hello world", "<p>Hello world</p>"),
        ("one\n\ntwo", "<p>one</p><p>two</p>"),
        ("line one\nline two", "<p>line one<br>line two</p>"),
        ("a  \nb", "<p>a<br>b</p>"),
        ("a\\\nb", "<p>a<br>b</p>"),
        (
            "**bold** and *it* and __b__ and _i_",
            "<p><strong>bold</strong> and <em>it</em> and <strong>b</strong> and <em>i</em></p>",
        ),
        ("***both***", "<p><em><strong>both</strong></em></p>"),
        ("**a *b* c**", "<p><strong>a <em>b</em> c</strong></p>"),
        ("~~gone~~", "<p><del>gone</del></p>"),
        ("snake_case_name and 2 * 3 * 4", "<p>snake_case_name and 2 * 3 * 4</p>"),
        ("a*b*c", "<p>a<em>b</em>c</p>"),
        ("`code <b>`", "<p><code>code &lt;b&gt;</code></p>"),
        ("`` a`b ``", "<p><code>a`b</code></p>"),
        ("\\*not em\\* and \\\\", "<p>*not em* and \\</p>"),
        ("# One\n## Two ##\n###### Six", "<h1>One</h1><h2>Two</h2><h6>Six</h6>"),
        ("#hashtag", "<p>#hashtag</p>"),
        ("---\n***\n___", "<hr><hr><hr>"),
        ("para\n---\nmore", "<p>para</p><hr><p>more</p>"),
        ("- a\n- b", "<ul><li>a</li><li>b</li></ul>"),
        ("* a\n+ b\n• c", "<ul><li>a</li><li>b</li><li>c</li></ul>"),
        ("Intro:\n- a\n- b\n\nOutro", "<p>Intro:</p><ul><li>a</li><li>b</li></ul><p>Outro</p>"),
        ("1. a\n2. b", "<ol><li>a</li><li>b</li></ol>"),
        ("3) a\n4) b", '<ol start="3"><li>a</li><li>b</li></ol>'),
        ("- a\n  - b\n    - c", "<ul><li>a<ul><li>b<ul><li>c</li></ul></li></ul></li></ul>"),
        ("- a\n\n- b", "<ul><li><p>a</p></li><li><p>b</p></li></ul>"),
        ("- a\n  more", "<ul><li>a<br>more</li></ul>"),
        (
            "Highlights:\n- one\n- two\nBest regards",
            "<p>Highlights:</p><ul><li>one</li><li>two</li></ul><p>Best regards</p>",
        ),
        ("1. one\n2. two\nBest regards", "<ol><li>one</li><li>two</li></ol><p>Best regards</p>"),
        ("> quote\n> more", "<blockquote><p>quote<br>more</p></blockquote>"),
        ("> a\nlazy", "<blockquote><p>a<br>lazy</p></blockquote>"),
        ("```\nx < 1\n```", "<pre><code>x &lt; 1\n</code></pre>"),
        ("```python\nprint(1)\n```", '<pre><code class="language-python">print(1)\n</code></pre>'),
        ("~~~\nopen fence", "<pre><code>open fence\n</code></pre>"),
        (
            "| a | b |\n|:--|--:|\n| 1 | 2 |",
            '<table><thead><tr><th align="left">a</th><th align="right">b</th></tr></thead>'
            '<tbody><tr><td align="left">1</td><td align="right">2</td></tr></tbody></table>',
        ),
        (
            "a|b\n-|-\nx|y\nz",
            "<table><thead><tr><th>a</th><th>b</th></tr></thead><tbody><tr><td>x</td><td>y</td></tr></tbody></table><p>z</p>",
        ),
        (
            "a|b\n-|-\n1|2|3\n4",
            "<table><thead><tr><th>a</th><th>b</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table><p>4</p>",
        ),
        (
            "| `x\\|y` |\n|---|\n| 1 |",
            "<table><thead><tr><th><code>x|y</code></th></tr></thead><tbody><tr><td>1</td></tr></tbody></table>",
        ),
        ("2020. A year", '<ol start="2020"><li>A year</li></ol>'),
        ("text\n2. no list", "<p>text<br>2. no list</p>"),
    ],
)
def test_the_supported_subset(source: str, expected: str) -> None:
    assert render(source) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("[label](https://example.org/x)", '<p><a href="https://example.org/x">label</a></p>'),
        ('[label](https://example.org "T")', '<p><a href="https://example.org" title="T">label</a></p>'),
        ("[m](mailto:a@example.org)", '<p><a href="mailto:a@example.org">m</a></p>'),
        ("[**b** x](https://example.org)", '<p><a href="https://example.org"><strong>b</strong> x</a></p>'),
        ("<https://example.org/a>", '<p><a href="https://example.org/a">https://example.org/a</a></p>'),
        ("<hello@example.org>", '<p><a href="mailto:hello@example.org">hello@example.org</a></p>'),
        (
            "see https://example.org/x.",
            '<p>see <a href="https://example.org/x">https://example.org/x</a>.</p>',
        ),
        (
            "(https://example.org/a_(b))",
            '<p>(<a href="https://example.org/a_(b)">https://example.org/a_(b)</a>)</p>',
        ),
        (
            "mail jane@example.org, now",
            '<p>mail <a href="mailto:jane@example.org">jane@example.org</a>, now</p>',
        ),
        ("`https://example.org`", "<p><code>https://example.org</code></p>"),
        (
            "[https://example.org](https://example.org)",
            '<p><a href="https://example.org">https://example.org</a></p>',
        ),
        (
            "[unclosed](https://example.org",
            '<p>[unclosed](<a href="https://example.org">https://example.org</a></p>',
        ),
        ("[a][b]", "<p>[a][b]</p>"),
    ],
)
def test_links_and_autolinks(source: str, expected: str) -> None:
    assert render(source) == expected


def test_raw_html_is_escaped_never_passed_through() -> None:
    result = to_html('a <script>alert(1)</script> <b onclick="x">b</b> & <!-- c --> <img src=x onerror=y>')
    assert "<script" not in result.html
    assert "<b " not in result.html
    assert "<img" not in result.html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in result.html
    assert "&amp;" in result.html
    assert [w.code for w in result.warnings] == [Code.PROSE_RAW_HTML.value]


def test_ampersand_entities_in_the_source_stay_literal() -> None:
    assert render("&amp; &lt;b&gt; &#60;") == "<p>&amp;amp; &amp;lt;b&amp;gt; &amp;#60;</p>"


@pytest.mark.parametrize(
    "target",
    [
        "javascript:alert(1)",
        "JaVaScRiPt:alert(1)",
        "data:text/html;base64,AAAA",
        "vbscript:x",
        "file:///etc/passwd",
        "//evil.example/x",
        "relative/path",
    ],
)
def test_unsafe_link_targets_render_as_text_with_a_warning(target: str) -> None:
    result = to_html(f"[click]({target})")
    assert result.html == "<p>click</p>"
    assert [w.code for w in result.warnings] == [Code.PROSE_LINK_SCHEME.value]


def test_a_scheme_split_by_whitespace_never_becomes_an_anchor() -> None:
    html = render("[click](java\tscript:alert(1)) [x](java\nscript:alert(1))")
    assert "<a" not in html


def test_relative_links_can_be_allowed_but_schemes_still_apply() -> None:
    options = ProseOptions(allow_relative_links=True)
    assert to_html("[a](docs/x.html)", options=options).html == '<p><a href="docs/x.html">a</a></p>'
    assert to_html("[a](javascript:x)", options=options).html == "<p>a</p>"


def test_unsafe_autolink_stays_text() -> None:
    result = to_html("<javascript:alert(1)>")
    assert result.html == "<p>&lt;javascript:alert(1)&gt;</p>"
    assert [w.code for w in result.warnings] == [Code.PROSE_LINK_SCHEME.value]


@pytest.mark.parametrize(
    ("source", "mode", "expected"),
    [
        ("![alt text](https://example.org/a.png)", ImageMode.ALT, "<p>alt text</p>"),
        ("![e](data:image/png;base64,AAAA)", ImageMode.ALT, "<p>e</p>"),
        ("![](https://example.org/a.png)", ImageMode.ALT, "<p></p>"),
        (
            "![logo](https://example.org/a.png)",
            ImageMode.KEEP,
            '<p><img src="https://example.org/a.png" alt="logo"></p>',
        ),
        ("![logo](cid:logo1)", ImageMode.KEEP, '<p><img src="cid:logo1" alt="logo"></p>'),
        ("![logo](http://example.org/a.png)", ImageMode.KEEP, "<p>logo</p>"),
        ("![logo](data:image/svg+xml;base64,AAAA)", ImageMode.KEEP, "<p>logo</p>"),
    ],
)
def test_images_degrade_to_alt_text_unless_kept_and_safe(source: str, mode: ImageMode, expected: str) -> None:
    assert render(source, images=mode) == expected


def test_options_heading_offset_soft_breaks_autolink() -> None:
    assert render("# T\n## U", heading_offset=1) == "<h2>T</h2><h3>U</h3>"
    assert render("###### T", heading_offset=3) == "<h6>T</h6>"
    assert render("a\nb", soft_breaks=SoftBreak.SPACE) == "<p>a b</p>"
    assert render("https://example.org", autolink=False) == "<p>https://example.org</p>"
    with pytest.raises(ValueError, match="heading_offset"):
        ProseOptions(heading_offset=6)


def test_platform_copy_sample_renders_as_the_legacy_renderer_shapes_it() -> None:
    source = (
        "Hi **Jane**,\n\nThree things:\n- first [link](https://example.org/a)\n• second\n- third\n\n"
        "Best,\nThe team\nhttps://example.org  hello@example.org"
    )
    assert render(source) == (
        '<p>Hi <strong>Jane</strong>,</p><p>Three things:</p><ul><li>first <a href="https://example.org/a">link</a></li>'
        "<li>second</li><li>third</li></ul>"
        '<p>Best,<br>The team<br><a href="https://example.org">https://example.org</a>  '
        '<a href="mailto:hello@example.org">hello@example.org</a></p>'
    )


def test_output_is_deterministic_and_input_is_not_mutated() -> None:
    source = "# T\n\n| a | b |\n|---|---|\n| **x** | `y` |\n\n- one\n  - two\n\n[l](https://example.org)\n"
    first = to_html(source)
    second = to_html(source)
    assert first == second
    assert source.startswith("# T")


def test_control_characters_and_line_endings_are_normalised() -> None:
    result = to_html("a\x00b\r\nc\rd\x01")
    assert "\x00" not in result.html
    assert result.html == "<p>a\ufffdb<br>c<br>d\ufffd</p>"
    assert [w.code for w in result.warnings] == [Code.PROSE_CONTROL_CHARS.value]


def test_wrap_document_builds_a_standalone_page_around_the_fragment() -> None:
    page = wrap_document("<p>x</p>", title="A & B", lang="de")
    assert page.startswith(
        '<!DOCTYPE html>\n<html lang="de"><head><meta charset="utf-8"><title>A &amp; B</title></head>'
    )
    assert "<body><p>x</p></body></html>" in page


# ── limits and hostile input ────────────────────────────────────────────────────────────────────────────────────


def test_the_input_size_cap_refuses_before_parsing() -> None:
    limits = replace(UNTRUSTED_LIMITS, source_bytes=64)
    with pytest.raises(LimitError) as caught:
        to_html("x" * 65, limits=limits)
    assert caught.value.code == "mdty.limit.source_bytes"
    assert caught.value.limit == "source_bytes" and caught.value.maximum == 64
    assert isinstance(caught.value, MdtyParseError)
    assert to_html("x" * 64, limits=limits).html == f"<p>{'x' * 64}</p>"


def test_multibyte_input_is_counted_in_bytes() -> None:
    limits = replace(UNTRUSTED_LIMITS, source_bytes=10)
    with pytest.raises(LimitError):
        to_html("\u20ac" * 4, limits=limits)  # 12 bytes


@pytest.mark.parametrize(
    "source",
    [
        "> " * 5000 + "x",
        "".join("  " * i + "- a\n" for i in range(100)),
        "> - " * 50 + "x",
        "x" * (UNTRUSTED_LIMITS.block_chars + 1),
        "*a " * (UNTRUSTED_LIMITS.block_chars // 3 + 10),
        "|a|b|\n|-|-|\n" + "|1|2|\n" * (UNTRUSTED_LIMITS.table_cells // 2),
    ],
    ids=["deep-quotes", "deep-lists", "quote-list", "long-paragraph", "long-emphasis", "huge-table"],
)
def test_pathological_input_is_refused_with_a_typed_limit_error(source: str) -> None:
    with pytest.raises(LimitError):
        to_html(source, limits=UNTRUSTED_LIMITS)


def test_deep_emphasis_nesting_is_capped() -> None:
    depth = UNTRUSTED_LIMITS.nesting_depth + 4
    with pytest.raises(LimitError):
        to_html("*a **b " * depth + "x" + " b** a*" * depth, limits=UNTRUSTED_LIMITS)


def test_quadratic_closer_patterns_hit_the_work_budget_not_the_clock() -> None:
    limits = replace(UNTRUSTED_LIMITS, ops=20_000)
    with pytest.raises(LimitError, match="limit ops exceeded"):
        to_html("a* " * 5000, limits=limits)


@pytest.mark.parametrize(
    "source",
    [
        "[" * 1200,
        "[a](" * 800,
        "`" * 1200,
        "` " * 1200,
        "![" * 800,
        "<" * 1200,
        "\\" * 1200,
        "*" * 1200,
        "_a" * 600,
        "~~" * 600,
        "![a](b)" * 800,
        "a  \n" * 1500,
    ],
    ids=[
        "brackets",
        "links",
        "ticks",
        "spaced-ticks",
        "images",
        "angles",
        "backslashes",
        "stars",
        "underscores",
        "tildes",
        "image-run",
        "hard-breaks",
    ],
)
def test_degenerate_inline_input_terminates_with_output_or_a_typed_error(source: str) -> None:
    try:
        result = to_html(source)
    except MdtyError:
        return
    assert "<script" not in result.html


def test_nul_and_surrogates_never_reach_the_output() -> None:
    result = to_html("a\x00b\ud800c")
    assert "\x00" not in result.html
    assert "\ud800" not in result.html
