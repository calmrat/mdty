"""`mdty lint` — the source security rules, the inline-embed and regex
heuristics, and the generated-html screen. Library-level (the CLI surface is
covered in `test_cli.py`, which owns the Typer import).
"""

import sys
import types
from enum import StrEnum
from typing import NamedTuple

from bdutils_mdtyparse import lint as lint_module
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
# The real docsparse screen is exercised in `test_lint_html.py` (integration: importing another package's
# html screen costs ~0.5 G instructions); here its answer is a stand-in, so this module's own mapping stays unit-tested.


def test_lint_html_maps_the_screen_findings_onto_issues(monkeypatch):
    """Severity folds to error/warning, the code, message, location and 1-based position carry over, and a
    finding outside the security family (the email lane's ``html.element.removed``) is dropped."""

    class Code(StrEnum):
        SCRIPT = "html.script.present"
        SRC = "html.src.remote"
        REMOVED = "html.element.removed"

    class Finding(NamedTuple):
        code: Code
        severity: str
        message: str
        location: str | None
        line: int | None
        col: int | None

    seen: list[str] = []

    def screen_html(html: str) -> list[Finding]:
        seen.append(html)
        return [
            Finding(Code.SCRIPT, "error", "a script", "script", 2, 1),
            Finding(Code.REMOVED, "warning", "email only", None, 3, 1),
            Finding(Code.SRC, "info", "remote", None, None, None),
        ]

    fake = types.ModuleType("bdutils_docsparse.htmlkit.screen")
    fake.screen_html = screen_html
    monkeypatch.setitem(sys.modules, "bdutils_docsparse.htmlkit.screen", fake)
    monkeypatch.setattr(lint_module, "html_screen_available", lambda: True)

    issues = lint_html("<p>x</p>")

    assert seen == ["<p>x</p>"]
    assert [(i.code, i.severity, i.line, i.col, i.message) for i in issues] == [
        ("html.script.present", "error", 2, 1, "html.script.present: a script [script]"),
        ("html.src.remote", "warning", None, None, "html.src.remote: remote"),
    ]


def test_lint_html_reports_nothing_without_docsparse(monkeypatch):
    monkeypatch.setattr(lint_module, "html_screen_available", lambda: False)
    assert lint_html('<script>x()</script><img src="javascript:x">') == []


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
