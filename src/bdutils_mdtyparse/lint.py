"""mdty lint — strict, security-minded checks on a document and its render.

``validate`` answers "is this document well-formed?"; ``lint`` answers "is
this document safe to render, and did the render stay safe?" It runs
:func:`bdutils_mdtyparse.validate.validate` unchanged (lint output is a
strict superset of validation output) and adds two families of checks, every
finding of which carries a **stable ``code``**:

* **Source rules** (:func:`lint`) — screen every text the document carries
  (string cells, block properties and bodies, annotation arguments, metadata
  values, text-encoded embed payloads) for injection shapes a renderer must
  never emit: ``<script>``-class raw HTML, ``javascript:`` URLs, inline
  event handlers, ``data:text/html`` URLs. ``embed(html)`` / ``embed(svg)``
  fences are flagged (warning) because the html target inlines those
  payloads verbatim — a feature for trusted documents, never for untrusted
  ones — and regex constraints that look catastrophically backtracking are
  flagged (warning; a heuristic).
* **Render rules** (:func:`lint_html`) — the screen against *generated*
  HTML, delegated to **docsparse's canonical ``htmlkit`` screen** (the one
  implementation that shares its policy — element set, attribute rule, URL
  allow-list — with docsparse's own neutralising pass). Linting our own
  render output is how a document that passed the source rules is proven
  not to have smuggled a construct through the renderer. ``bdutils_docsparse``
  is an optional collaboration of this package (the same rule as its document
  targets, which arrive as a plugin): :func:`html_screen_available` says
  whether this process can run it.

Severities: ``error`` = do not render untrusted (or, for ``mdty.render.failed``,
cannot render at all); ``warning`` = a reviewer must decide. The ``lint``
CLI renders a chrome-free html fragment and checks both ends in one pass,
stamping the spec identity (protocol + declared document version) on the
report.
"""

import importlib.util
import re

from .codes import SecurityCode
from .language.annotations import Annotation
from .language.limits import ParseLimits
from .language.models import Dataset, Document, Embed
from .validate import Issue, validate

__all__ = ["SOURCE_RULES", "html_screen_available", "lint", "lint_html"]

#: The screen codes the rendered-html screen reports: true for any untrusted
#: renderer, emitted by docsparse's htmlkit screen and declared in the shared checks manifest
#: (``checkszero``). ``html.element.removed`` stays with the email lane — which elements an email
#: client strips is a compatibility judgement, not a security one. The spellings are literals so
#: this module needs nothing at import time; ``tests/test_lint.py`` binds every one of them to the
#: manifest (declared, area ``html``, group ``safety``), so a re-spell cannot drift past the suite.
_SCREEN_SECURITY_CODES = frozenset(
    {
        "html.script.present",
        "html.iframe.present",
        "html.attr.event_handler",
        "html.url.scheme",
        "html.src.remote",
    }
)

#: ``<script``-style constructs — an element whose content is executable or a
#: document-level side effect when inlined by an html renderer.
_RAW_HTML_RE = re.compile(r"<\s*(iframe|object|embed|form|base|meta|link|style)\b", re.IGNORECASE)
_SCRIPT_RE = re.compile(r"<\s*script\b", re.IGNORECASE)
#: A ``javascript:`` URL in a link *target* — the markdown-target form in a
#: cell (``[text](javascript:…)``). Deliberately not bare ``javascript:`` in
#: prose: prose about the scheme is not an injection.
_MD_JS_URL_RE = re.compile(r"\]\(\s*javascript\s*:", re.IGNORECASE)
_MD_DATA_HTML_RE = re.compile(r"\]\(\s*data\s*:\s*text/html", re.IGNORECASE)
#: An inline handler in *free text* — a warning-level heuristic; the
#: rendered-html judgement belongs to docsparse's screen, where a real
#: tokenizer knows an attribute from escaped text content.
_EVENT_HANDLER_RE = re.compile(r"\bon[a-z]{3,}=", re.IGNORECASE)
#: A quantified group that itself contains a quantifier — ``(a+)+`` — the
#: classic catastrophic-backtracking shape. A heuristic: it flags shapes,
#: not proven blow-ups (the pattern is only ever a review prompt).
_BACKTRACK_RE = re.compile(r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)[+*?]")

#: ``(code, severity, pattern, message)`` — the source rules, applied to
#: every text the document carries. First match per rule per text (message
#: quotes it); full paths are in the surrounding ``[dataset]`` context.
SOURCE_RULES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    (SecurityCode.SCRIPT.value, "error", _SCRIPT_RE, "carries a <script> tag"),
    (SecurityCode.RAW_HTML.value, "error", _RAW_HTML_RE, "carries a raw HTML element"),
    (SecurityCode.JS_URL.value, "error", _MD_JS_URL_RE, "carries a javascript: link target"),
    (SecurityCode.DATA_URL.value, "warning", _MD_DATA_HTML_RE, "carries a data:text/html link target"),
    (
        SecurityCode.EVENT_HANDLER.value,
        "warning",
        _EVENT_HANDLER_RE,
        "carries an inline on…= event handler",
    ),
)


def lint(
    document: Document,
    *,
    kind: str | None = None,
    limits: ParseLimits | None = None,
) -> list[Issue]:
    """Validation plus the source rules — every finding carries its ``code``.

    The validate findings are returned unchanged (their ``code`` is ``None``:
    they predate the code registry); the rules added here are documented on
    :data:`SOURCE_RULES` and the two structural ones below it.  *kind* and *limits* are
    :func:`~bdutils_mdtyparse.validate.validate`'s own — a caller that judges a document against an explicit
    kind (or under the untrusted preset) passes them here and must NOT also call ``validate`` itself: this
    function already ran it, and a second run reports every finding twice.
    """
    issues = validate(document, kind=kind, limits=limits)
    for ds in document.datasets:
        _lint_dataset(ds, issues)
    return issues


def html_screen_available() -> bool:
    """Whether this process can run the canonical html screen (docsparse importable).

    The screen is docsparse's — one policy shared with its own neutralising
    pass — and docsparse is an *optional* collaboration of this package, the
    same rule as its document targets (a plugin this build loads only because
    docsparse published it): offered when importable, absent otherwise.
    :func:`lint_html` then reports nothing, and the CLI says so rather than
    pretending the check passed.
    """
    return importlib.util.find_spec("bdutils_docsparse") is not None


def lint_html(html: str) -> list[Issue]:
    """Screen *generated* HTML through docsparse's canonical ``htmlkit`` screen.

    Feed it the renderer's own output (the html target's fragment with
    ``standalone=False``, an email body fragment) — any finding here is
    necessarily data-borne, because the renderer's own chrome (standalone
    pages, htmx wiring, stylesheets) is out of scope by construction.

    One implementation, one vocabulary: the detection, the policy
    (``HtmlPolicy`` — the element set and URL allow-list its own
    neutralising pass uses) and the codes are
    ``bdutils_docsparse.htmlkit.screen_html``'s, mapped onto this module's
    :class:`Issue` with their severities and, when the tokenizer knows
    them, 1-based positions. It reports the **security family** —
    ``html.script.present``, ``html.iframe.present``, ``html.attr.event_handler``,
    ``html.url.scheme``, ``html.src.remote`` — and drops
    ``html.element.removed``: which elements an *email* client strips
    (``svg``, ``canvas``, …) is a compatibility judgement for that lane,
    while these five are true for any untrusted renderer. Returns an empty
    list when docsparse is not installed — see
    :func:`html_screen_available`.
    """
    if not html_screen_available():
        return []
    # The concrete module, not the lazy ``htmlkit`` façade: the façade resolves
    # names through ``__getattr__`` (typed as ``object``), which the type
    # checker cannot call. Optional dependency either way — checked above.
    from bdutils_docsparse.htmlkit.screen import screen_html

    return [
        Issue(
            "error" if finding.severity == "error" else "warning",
            None,
            None,
            None,
            f"{finding.code.value}: {finding.message}"
            + (f" [{finding.location}]" if finding.location else ""),
            finding.line,
            finding.col,
            finding.code.value,
        )
        for finding in screen_html(html)
        if finding.code in _SCREEN_SECURITY_CODES
    ]


# ---------------------------------------------------------------------------
# Source traversal
# ---------------------------------------------------------------------------


def _lint_dataset(ds: Dataset, issues: list[Issue]) -> None:
    for ci, col in enumerate(ds.columns):
        pattern = col.type_spec.regex
        if pattern is not None and _BACKTRACK_RE.search(pattern):
            issues.append(
                _finding(
                    "warning",
                    SecurityCode.REGEX_BACKTRACKING.value,
                    f"[{ds.name}] {col.name}: regex {pattern!r} looks catastrophically backtracking "
                    "((a+)+-shaped) — simplify before enabling it on untrusted input",
                    (col.line, col.col),
                    ds,
                    col.name,
                )
            )
        for annotation in col.annotations:
            _lint_annotation(annotation, ds, f"[{ds.name}] {col.name}", (col.line, col.col), issues)
        for ri, row in enumerate(ds.rows):
            value = row[ci]
            if isinstance(value, Embed):
                _lint_embed(value, ds, col.name, ri, issues)
            elif isinstance(value, str) and value:
                _scan_text(
                    value,
                    f"[{ds.name}] {col.name}",
                    ds.cell_position(ri, ci) or (None, None),
                    ds,
                    col.name,
                    ri,
                    issues,
                )
    for block in ds.blocks:
        for key, value in block.properties.items():
            if value:
                _scan_text(
                    value,
                    f"[{ds.name}] block {block.type} property {key}",
                    (block.property_lines.get(key, block.line), None),
                    ds,
                    None,
                    None,
                    issues,
                )
        if block.body:
            _scan_text(
                block.body, f"[{ds.name}] block {block.type} body", (block.line, None), ds, None, None, issues
            )
    for embed in ds.embeds:
        _lint_embed(embed, ds, None, None, issues)
    meta = ds.metadata
    if meta is None:
        return
    for key in ("description", "source", "schema_url", "generated"):
        value = getattr(meta, key)
        if value:
            _scan_text(
                value,
                f"[{ds.name}] metadata {key}",
                (meta.key_lines.get(key, meta.line), None),
                ds,
                None,
                None,
                issues,
            )
    for key, value in meta.extra.items():
        if value:
            _scan_text(
                value,
                f"[{ds.name}] metadata {key}",
                (meta.key_lines.get(key, meta.line), None),
                ds,
                None,
                None,
                issues,
            )
    for annotation in meta.annotations:
        _lint_annotation(
            annotation,
            ds,
            f"[{ds.name}] metadata",
            (meta.key_lines.get(f"@{annotation.concept}", meta.line), None),
            issues,
        )


def _lint_annotation(
    annotation: Annotation, ds: Dataset, where: str, at: tuple[int | None, int | None], issues: list[Issue]
) -> None:
    for key, value in annotation.args.items():
        if value:
            _scan_text(value, f"{where} @{annotation.concept}({key})", at, ds, None, None, issues)


def _lint_embed(embed: Embed, ds: Dataset, column: str | None, row: int | None, issues: list[Issue]) -> None:
    at = (embed.line or None, None)
    if embed.syntax in ("html", "svg"):
        issues.append(
            _finding(
                "warning",
                SecurityCode.INLINE_EMBED.value,
                f"[{ds.name}] embed({embed.syntax}): the payload is inlined verbatim by the html target — "
                "render only for trusted documents",
                at,
                ds,
                column,
                row,
            )
        )
    if embed.encoding == "text" and embed.content:
        # Base64/hex/compressed payloads are opaque to a text screen on
        # purpose: decoding (and decompressing) them here would hand a
        # document control over lint's own memory budget.
        _scan_text(embed.content, f"[{ds.name}] embed({embed.syntax})", at, ds, column, row, issues)


def _scan_text(
    text: str,
    where: str,
    at: tuple[int | None, int | None],
    ds: Dataset,
    column: str | None,
    row: int | None,
    issues: list[Issue],
) -> None:
    for code, severity, pattern, label in SOURCE_RULES:
        match = pattern.search(text)
        if match is not None:
            issues.append(
                _finding(severity, code, f"{where} {label}: {match.group(0)!r}", at, ds, column, row)
            )


def _finding(
    severity: str,
    code: str,
    message: str,
    at: tuple[int | None, int | None],
    ds: Dataset | None,
    column: str | None = None,
    row: int | None = None,
) -> Issue:
    line, col = at
    return Issue(
        severity,
        ds.name if ds is not None else None,
        column,
        row,
        message,
        line or None,
        col or None,
        code,
    )
