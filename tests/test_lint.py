"""`mdty lint` — the source security rules, the inline-embed and regex
heuristics, and the generated-html screen. Library-level (the CLI surface is
covered in `test_cli.py`, which owns the Typer import).
"""

from bdutils_mdtyparse.codes import SecurityCode
from bdutils_mdtyparse.language.parser import parse
from bdutils_mdtyparse.lint import lint, lint_html
from bdutils_mdtyparse.validate import validate

HEADER = "> format: mdty\n> version: 1.0\n\n"


def _codes(issues) -> list[str]:
    return [i.code for i in issues if i.code is not None]


_SECURITY = frozenset(member.value for member in SecurityCode)


def _security_codes(issues) -> list[str]:
    return [c for c in _codes(issues) if c in _SECURITY]


def test_clean_document_adds_nothing_beyond_validate():
    doc = parse(HEADER + "# T\n| a: str |\n|---|\n| hello |\n")
    assert lint(doc) == validate(doc) == []


def test_script_in_a_cell_is_an_error_with_its_position():
    doc = parse(HEADER + "# T\n| a: str |\n|---|\n| <script>alert(1)</script> |\n")
    script = [i for i in lint(doc) if i.code == "mdty.security.script"]
    assert len(script) == 1
    assert script[0].severity == "error"
    assert (script[0].dataset, script[0].column, script[0].row) == ("T", "a", 0)
    assert (script[0].line, script[0].col) == (7, 3)


def test_markdown_javascript_link_target_is_an_error():
    doc = parse(HEADER + "# T\n| a: str |\n|---|\n| [click](javascript:alert(1)) |\n")
    assert _security_codes(lint(doc)) == ["mdty.security.js_url"]


def test_data_text_html_link_target_is_a_warning():
    doc = parse(HEADER + "# T\n| a: str |\n|---|\n| [x](data:text/html,<b>hi</b>) |\n")
    found = [i for i in lint(doc) if i.code == "mdty.security.data_url"]
    assert len(found) == 1 and found[0].severity == "warning"


def test_event_handler_in_text_is_a_review_warning():
    doc = parse(HEADER + "# T\n| a: str |\n|---|\n| onerror=alert(1) |\n")
    found = [i for i in lint(doc) if i.code == "mdty.security.event_handler"]
    assert len(found) == 1 and found[0].severity == "warning"


def test_plain_prose_is_not_flagged():
    """Prose about javascript or with an "one =" style phrase must not
    trip the URL or handler rules — precision is the point."""
    doc = parse(HEADER + "# T\n| a: str |\n|---|\n| one = 2, only=3, javascript is a language |\n")
    assert _security_codes(lint(doc)) == []


def test_inline_embed_html_is_flagged_and_its_text_payload_screened():
    doc = parse(HEADER + "# T\n| a: str |\n|---|\n| x |\n\n```embed(html)\n<script>alert(1)</script>\n```\n")
    codes = _security_codes(lint(doc))
    assert "mdty.security.inline_embed" in codes
    assert "mdty.security.script" in codes


def test_inline_embed_svg_column_is_flagged():
    doc = parse(
        HEADER + "# T\n| id: int | icon: embed(svg, encoding=base64) |\n|---|---|\n" + "| 1 | PHN2Zy8+ |\n"
    )
    found = [i for i in lint(doc) if i.code == "mdty.security.inline_embed"]
    assert len(found) == 1 and found[0].severity == "warning"


def test_regex_backtracking_heuristic_flags_shapes_not_safe_patterns():
    unsafe = parse(HEADER + "# T\n| a: str [(a+)+] |\n|---|\n| aaa |\n")
    assert "mdty.security.regex_backtracking" in _security_codes(lint(unsafe))

    safe = parse(HEADER + "# T\n| a: str [^[a-z]+$] |\n|---|\n| hello |\n")
    assert _security_codes(lint(safe)) == []


# ── lint_html ──────────────────────────────────────────────────────────────


def test_lint_html_flags_emitted_constructs_with_positions():
    """The rendered-html findings are docsparse's canonical screen's codes
    (`html.script.present`, `html.iframe.present`, `html.attr.event_handler`, `html.url.scheme`,
    `html.src.remote`) — one vocabulary across the platform — with the
    tokenizer's 1-based positions."""
    html = '<p>hi</p>\n<img src=x onerror=alert(1)>\n<a href="javascript:x()">y</a>\n<iframe src="https://example.org"></iframe>\n'
    issues = lint_html(html)
    assert [(i.code, i.severity, i.line) for i in issues] == [
        ("html.url.scheme", "warning", 2),  # src=x has no scheme (policy refuses it)
        ("html.attr.event_handler", "error", 2),
        ("html.url.scheme", "error", 3),
        ("html.iframe.present", "error", 4),
        ("html.src.remote", "warning", 4),
    ]

    script = lint_html("<p>\n<script>x()</script>\n</p>")
    assert [(i.code, i.severity, i.line) for i in script] == [("html.script.present", "error", 2)]


def test_lint_html_ignores_escaped_text_that_looks_like_markup():
    """The generated fragment's text content is escaped — a cell carrying
    `onerror=` or a refused javascript: link lands there as *text*, harmless.
    The canonical screen's tokenizer knows an attribute from text content,
    so only the actual emitted constructs above count."""
    html = "<table><tr><td>onerror=x and [click](javascript:alert(1)) and &lt;script&gt;</td></tr></table>"
    assert lint_html(html) == []


def test_lint_html_clean_fragment_is_clean():
    html = '<p>hello <a href="https://example.org/x" rel="noopener noreferrer">source</a></p>'
    assert lint_html(html) == []


def test_the_screen_code_set_is_declared_in_the_shared_manifest() -> None:
    """The rendered-html screen's codes are docsparse's screen labels: one spelling, declared once.

    A re-spell in the shared manifest (``checkszero``) fails here, so this set cannot drift from the
    labels docsparse's screen emits. Each one must also *grade* as blocking at the publish level —
    which is the claim this set makes (safety findings and refused remote loads both block there).
    """
    from bdutils_checkszero import MANIFEST, Level, parse_label

    from bdutils_mdtyparse.lint import _SCREEN_SECURITY_CODES

    for code in _SCREEN_SECURITY_CODES:
        assert parse_label(code).area.value == "html"
        assert MANIFEST.severity_for(code, Level.PUBLISH).value == "error"
    assert "html.element.removed" not in _SCREEN_SECURITY_CODES  # the email lane's compatibility call
