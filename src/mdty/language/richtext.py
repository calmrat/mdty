"""Rich-text cells — the safe inline Markdown subset allowed inside ``str`` values.

A ``str`` cell MAY carry a small, non-nesting inline subset so prose columns
stay readable in the source *and* render safely:

===================  ==================  ============================
Source               Concept             HTML emitted
===================  ==================  ============================
``*em*``             ``html.emphasis``   ``<em>``
``**strong**``       ``html.strong``     ``<strong>``
``` `code` ```       ``html.code``       ``<code>``
``[text](url)``      ``html.link``       ``<a href>`` (safe schemes only)
===================  ==================  ============================

The cell's *data* value is never changed — :func:`parse_inline` is a renderer
concern; converters call :func:`to_html` / :func:`to_plain` on the raw string.
Unterminated or unsupported markers stay literal; only ``http``, ``https``
and ``mailto`` links are emitted (everything else renders as plain text).
"""

import html as _html
import re
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlparse

from bdutils_corezero.web_vocabulary import SAFE_LINK_SCHEMES

#: Link schemes a renderer may emit.  Anything else stays literal text.
SAFE_SCHEMES = SAFE_LINK_SCHEMES

_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


class RunKind(StrEnum):
    """The kind of an inline run."""

    TEXT = "text"
    EMPHASIS = "emphasis"
    STRONG = "strong"
    CODE = "code"
    LINK = "link"


@dataclass(frozen=True, slots=True)
class Run:
    """One inline run: literal text, emphasis/strong/code, or a link."""

    kind: RunKind
    text: str
    href: str | None = None


def parse_inline(text: str) -> list[Run]:
    """Split *text* into runs.  Best-effort, non-nesting, never raises."""
    runs: list[Run] = []
    buf: list[str] = []
    i = 0
    n = len(text)

    def flush() -> None:
        if buf:
            runs.append(Run(RunKind.TEXT, "".join(buf)))
            buf.clear()

    while i < n:
        ch = text[i]

        if ch == "`":
            j = text.find("`", i + 1)
            if j > i + 1:
                flush()
                runs.append(Run(RunKind.CODE, text[i + 1 : j]))
                i = j + 1
                continue

        elif text.startswith("**", i):
            j = _find_close(text, i + 2, "**")
            if j > i + 2:
                flush()
                runs.append(Run(RunKind.STRONG, text[i + 2 : j]))
                i = j + 2
                continue

        elif ch == "*":
            j = _find_close(text, i + 1, "*")
            if j > i + 1:
                flush()
                runs.append(Run(RunKind.EMPHASIS, text[i + 1 : j]))
                i = j + 1
                continue

        elif ch == "[":
            match = _LINK_RE.match(text, i)
            if match is not None:
                flush()
                runs.append(Run(RunKind.LINK, match.group(1), match.group(2)))
                i = match.end()
                continue

        buf.append(ch)
        i += 1

    flush()
    return runs


def to_html(text: str) -> str:
    """Render *text* as escaped HTML with the inline subset applied."""
    parts: list[str] = []
    for run in parse_inline(text):
        match run.kind:
            case RunKind.TEXT:
                parts.append(_html.escape(run.text))
            case RunKind.CODE:
                parts.append(f"<code>{_html.escape(run.text)}</code>")
            case RunKind.STRONG:
                parts.append(f"<strong>{_html.escape(run.text)}</strong>")
            case RunKind.EMPHASIS:
                parts.append(f"<em>{_html.escape(run.text)}</em>")
            case RunKind.LINK:
                if is_safe_href(run.href or ""):
                    href = _html.escape(run.href or "", quote=True)
                    parts.append(f'<a href="{href}" rel="noopener noreferrer">{_html.escape(run.text)}</a>')
                else:
                    parts.append(_html.escape(f"[{run.text}]({run.href})"))
    return "".join(parts)


def to_plain(text: str) -> str:
    """The text with markers stripped — for attributes and CSV-style output."""
    return "".join(run.text for run in parse_inline(text))


def is_safe_href(href: str) -> bool:
    """Whether *href* may be emitted as a link target."""
    parsed = urlparse(href)
    return bool(parsed.scheme) and parsed.scheme.lower() in SAFE_SCHEMES


def _find_close(text: str, start: int, marker: str) -> int:
    """Index of a *closing* emphasis marker, honouring word boundaries.

    ``2*3*4`` stays literal: a marker preceded by an alphanumeric does not
    open emphasis, content may not start with whitespace, and a marker
    followed by an alphanumeric does not close it.  Returns ``-1`` when no
    closing marker qualifies.
    """
    open_at = start - len(marker)
    if open_at > 0 and text[open_at - 1].isalnum():
        return -1
    if start >= len(text) or text[start].isspace():
        return -1
    i = start
    while True:
        j = text.find(marker, i)
        if j < 0:
            return -1
        if j > start and not text[j - 1].isspace():
            after = j + len(marker)
            if after >= len(text) or not text[after].isalnum():
                return j
        i = j + 1


__all__ = ["SAFE_SCHEMES", "Run", "RunKind", "is_safe_href", "parse_inline", "to_html", "to_plain"]
