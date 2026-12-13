"""Row / cell lexing for TMD tables — split, unescape, separator detection.

Also the fenced-block helpers (§10): a block is a standard Markdown fence
whose info string names the block type::

    ```timeline
    x: year
    marker: arch
    ```
"""

import re

from ..exceptions import LimitError, MdtyParseError
from .limits import Limit

# Matches a standard Markdown separator row:  |---|---:|:---:|  etc.
_SEPARATOR_RE = re.compile(r"^\s*\|(\s*:?-{3,}:?\s*\|)+\s*$")

# Opening fence: three or more backticks, optional info string without backticks.
_FENCE_RE = re.compile(r"^(`{3,})\s*([^`]*?)\s*$")

# Unbalanced backtick count signals an unclosed multi-line cell.
_UNESCAPED_BTICK_RE = re.compile(r"(?<!\\)`")

# A line ends at LF, CRLF or a lone CR — and nowhere else (SPEC §1.2). VT, FF, NEL, U+2028 and
# U+2029 are ordinary data inside a cell, which ``str.splitlines()`` would have split on.
_LINE_BREAK_RE = re.compile(r"\r\n|\r|\n")

# A fence line for prose code blocks: three or more backticks or tildes, then the info string.
_CODE_FENCE_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")

# The leading identifier of a fence info string — ``embed`` in ``embed(svg)``, ``timeline`` in ``timeline``.
_FENCE_HEAD_RE = re.compile(r"^[^\s(]*")

# The minimum length of a fence (SPEC §10.5) and the characters a fence is made of.
MIN_FENCE = 3
FENCE_CHAR = "`"


def split_lines(text: str) -> list[str]:
    """Split *text* into lines on LF, CRLF and lone CR only (SPEC §1.2).

    A trailing line break does not start another (empty) line, like ``str.splitlines()``;
    every other Unicode line separator stays inside its line.
    """
    lines = _LINE_BREAK_RE.split(text)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def count_line_breaks(text: str) -> int:
    """Number of line breaks in *text* without building the lines (a limit pre-check)."""
    return text.count("\n") + text.count("\r") - text.count("\r\n")


def fence_head(info: str) -> str:
    """The identifier a fence info string starts with: ``embed`` for ``embed(svg)``, ``\"\"`` for none.

    Only an *exact* identifier is reserved (``embed``, ``template``, ``include``): ``embedded-note``
    is a different, ordinary id.
    """
    match = _FENCE_HEAD_RE.match(info.strip())
    return match.group() if match is not None else ""


def code_fence_open(line: str) -> tuple[str, int, str] | None:
    """``(char, length, info)`` when *line* opens a Markdown code fence (backticks or tildes), else ``None``.

    A backtick fence's info string may not contain a backtick (CommonMark), which keeps an inline
    code span such as ```` ```x``` ```` from reading as a fence opener.
    """
    match = _CODE_FENCE_RE.match(line.strip())
    if match is None:
        return None
    marker, info = match.group(1), match.group(2).strip()
    if marker[0] == FENCE_CHAR and FENCE_CHAR in info:
        return None
    return marker[0], len(marker), info


def closes_code_fence(line: str, char: str, length: int) -> bool:
    """Whether *line* closes a code fence of *char* x *length*: only that char, at least as many."""
    stripped = line.strip()
    return len(stripped) >= length and stripped == char * len(stripped)


def fence_for(payload: str) -> str:
    """The shortest backtick fence that cannot be closed by a line of *payload*.

    A fence closes on a line of backticks at least as long as its opener (§10.5), so the opener
    is one longer than the longest backtick-only line of the payload, never fewer than three.
    """
    longest = 0
    for line in split_lines(payload):
        stripped = line.strip()
        if stripped and stripped == FENCE_CHAR * len(stripped):
            longest = max(longest, len(stripped))
    return FENCE_CHAR * max(MIN_FENCE, longest + 1)


# ---------------------------------------------------------------------------
# Fenced blocks
# ---------------------------------------------------------------------------


def fence_open(line: str) -> tuple[str, str] | None:
    """Return ``(fence, info)`` if *line* opens a fenced block, else ``None``."""
    match = _FENCE_RE.match(line.strip())
    if match is None:
        return None
    return match.group(1), match.group(2).strip()


def is_fence_close(line: str, fence: str) -> bool:
    """Whether *line* closes a block opened with *fence* (same or longer)."""
    stripped = line.strip()
    return len(stripped) >= len(fence) and stripped == "`" * len(stripped)


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------


def is_separator_row(line: str) -> bool:
    """Return ``True`` if *line* is a valid Markdown table separator."""
    return bool(_SEPARATOR_RE.match(line))


def is_table_row(line: str) -> bool:
    """Return ``True`` if *line* starts with a pipe (a table row boundary)."""
    stripped = line.strip()
    return stripped.startswith("|") and len(stripped) >= 2


def split_row(line: str) -> list[str]:
    """Split a table row into cells on unescaped ``|`` characters.

    Leading and trailing ``|`` (the outer frame) are stripped.  Escaped
    pipes ``\\|`` stay inside the cell raw text and are later unescaped
    by :func:`unescape`.

    A row MUST be framed by unescaped pipes at both ends (§2, §4.6): a row
    that is not is a parse error, never a best-effort split — the last cell
    of ``| a | b`` would otherwise be silently dropped.
    """
    return [raw for raw, _ in split_row_spans(line)]


def split_row_spans(line: str) -> list[tuple[str, int]]:
    """:func:`split_row`, each cell paired with where its content starts.

    The offset is a 0-based index into *line* itself (leading indentation
    included) of the cell's first non-blank character — or of the cell's
    first character when it is blank — so a caller can turn it into a
    ``(line, column)`` position, also across the ``\\n`` joins of a
    multi-line row.
    """
    text = line.strip()
    if not text.startswith("|") or text.count("|") < 2:
        raise MdtyParseError(f"not a table row: {text!r}")
    if not _ends_with_unescaped_pipe(text):
        raise MdtyParseError(
            f"table row is not closed with '|' — refusing to guess where its last cell ends: {text!r}"
        )
    base = len(line) - len(line.lstrip()) + 1  # offset of text[1] inside *line*
    inner = text[1:-1]
    pieces: list[tuple[str, int]] = []  # (raw cell text, its start inside *inner*)
    buf: list[str] = []
    start = 0
    i = 0
    while i < len(inner):
        ch = inner[i]
        if ch == "\\" and i + 1 < len(inner):
            buf.append(ch)
            buf.append(inner[i + 1])
            i += 2
            continue
        if ch == "|":
            pieces.append(("".join(buf), start))
            buf = []
            i += 1
            start = i
            continue
        buf.append(ch)
        i += 1
    pieces.append(("".join(buf), start))
    return [
        (raw, base + begin + (len(raw) - len(raw.lstrip()) if raw.strip() else 0)) for raw, begin in pieces
    ]


def position_in(text: str, offset: int, first_line: int) -> tuple[int, int]:
    """1-based ``(line, column)`` of *offset* in *text*, which starts on *first_line*."""
    newline = text.rfind("\n", 0, offset)
    return first_line + text.count("\n", 0, offset), offset - (newline + 1) + 1


def nesting_depth(text: str) -> int:
    """The deepest nesting of ``{…}`` and ``[…]`` in *text*, outside double-quoted strings.

    Linear and non-recursive — the guard that runs *before* anything recursive (an inline-object
    type, a JSON literal) looks at the text, so a nesting bomb is a :class:`LimitError`, never a
    ``RecursionError``.
    """
    depth = deepest = 0
    in_string = False
    skip = False
    for ch in text:
        if skip:
            skip = False
        elif ch == "\\":
            skip = True
        elif ch == '"':
            in_string = not in_string
        elif not in_string:
            if ch in "{[":
                depth += 1
                deepest = max(deepest, depth)
            elif ch in "}]":
                depth = max(0, depth - 1)
    return deepest


def count_unescaped_backticks(line: str) -> int:
    """Count backtick characters not preceded by ``\\``."""
    return len(_UNESCAPED_BTICK_RE.findall(line))


def _ends_with_unescaped_pipe(text: str) -> bool:
    """Whether *text* ends with a ``|`` that is not backslash-escaped."""
    if not text.endswith("|"):
        return False
    backslashes = 0
    i = len(text) - 2
    while i >= 0 and text[i] == "\\":
        backslashes += 1
        i -= 1
    return backslashes % 2 == 0


def join_multiline_row(lines: list[str], start: int, *, max_chars: int | None = None) -> tuple[str, int]:
    """If a data row has unclosed backtick cells, consume continuation lines.

    Returns the joined row text and the number of lines consumed (≥ 1). The scan is linear in
    the text it consumes (backticks are counted per line, never by re-reading the joined text),
    and *max_chars* — the ``cell_chars`` bound — stops an unclosed backtick from swallowing the
    rest of the document: past it a :class:`LimitError` is raised at the row that opened the cell.
    """
    pieces = [lines[start]]
    ticks = count_unescaped_backticks(lines[start])
    total = len(lines[start])
    while ticks % 2 != 0:
        nxt = start + len(pieces)
        if nxt >= len(lines):
            raise MdtyParseError("unclosed backtick cell — no closing ` found")
        pieces.append(lines[nxt])
        ticks += count_unescaped_backticks(lines[nxt])
        total += len(lines[nxt]) + 1
        if max_chars is not None and total > max_chars:
            raise LimitError(Limit.CELL_CHARS.value, max_chars, None)
    return "\n".join(pieces), len(pieces)


def unescape(cell: str) -> str:
    """Process TMD escape sequences in a raw cell value.

    ``\\|`` → ``|``,  ``\\\\`` → ``\\``,  ``\\` `` → `` `` ``,
    ``\\n`` → newline.
    """
    out: list[str] = []
    i = 0
    while i < len(cell):
        ch = cell[i]
        if ch == "\\" and i + 1 < len(cell):
            nxt = cell[i + 1]
            if nxt == "n":
                out.append("\n")
            elif nxt in ("|", "\\", "`"):
                out.append(nxt)
            else:
                # Unknown escape — keep verbatim
                out.append(ch)
                out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def strip_body_comments(body_lines: list[str]) -> list[str]:
    """Drop comment lines from a property/definition body (§7).

    Recognised: ``%% …`` to end of line, ``# …`` to end of line, and
    ``<!-- … -->`` spans (single- or multi-line) at the start of a line.
    An unclosed ``<!--`` is a parse error (§7): swallowing the rest of the
    body silently is exactly the failure mode the rule exists to prevent.
    Embed payloads are *not* passed through this — their body is raw.
    """
    return [text for _, text in strip_body_comments_numbered(body_lines, None)]


def strip_body_comments_numbered(body_lines: list[str], first_line: int | None) -> list[tuple[int, str]]:
    """:func:`strip_body_comments`, each kept line with its 1-based source line.

    *first_line* is the source line of ``body_lines[0]``; an unclosed
    comment is then reported at the line that opened it.  With ``None`` the
    numbers are relative (0-based) and no position is attached to errors.
    """
    out: list[tuple[int, str]] = []
    in_comment = False
    opened_at = 0
    for number, raw in enumerate(body_lines, start=first_line or 0):
        text = raw.strip()
        if in_comment:
            if "-->" not in text:
                continue
            text = text.split("-->", 1)[1].strip()
            in_comment = False
        if text.startswith("#") or text.startswith("%%"):
            continue
        while text.startswith("<!--"):
            end = text.find("-->")
            if end < 0:
                in_comment = True
                opened_at = number
                text = ""
                break
            text = text[end + 3 :].strip()
        if text:
            out.append((number, text))
    if in_comment:
        raise MdtyParseError(
            "unclosed '<!--' comment in a block body", line=opened_at if first_line is not None else None
        )
    return out


__all__ = [
    "FENCE_CHAR",
    "MIN_FENCE",
    "closes_code_fence",
    "code_fence_open",
    "count_line_breaks",
    "count_unescaped_backticks",
    "fence_for",
    "fence_head",
    "fence_open",
    "is_fence_close",
    "is_separator_row",
    "is_table_row",
    "join_multiline_row",
    "nesting_depth",
    "position_in",
    "split_lines",
    "split_row",
    "split_row_spans",
    "strip_body_comments",
    "strip_body_comments_numbered",
    "unescape",
]
