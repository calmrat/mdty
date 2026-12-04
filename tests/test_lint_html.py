"""`lint_html` against the REAL docsparse screen (integration tier).

Importing docsparse's ``htmlkit`` screen costs ~0.5 G instructions — it is another package's code, an optional
collaborator of this one — so these three tests run in the integration lane (listed in ``bdutils_integration_paths``);
``test_lint.py`` keeps the unit-tier tests of this package's own mapping with a stand-in screen.
"""

import pytest

from bdutils_mdtyparse.lint import lint_html

pytestmark = pytest.mark.integration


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
