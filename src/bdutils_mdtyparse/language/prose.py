"""Prose — the Markdown between a document's structure, kept verbatim and indexed (SPEC §2.5).

A ``.mdty`` file is also a Markdown file, and the text around its tables is part of the
document, not noise: headings, paragraphs, lists, quotes, code blocks, untyped tables,
figures. The parser keeps every such run of lines as a :class:`Prose` — its source, line for
line — and indexes it here into :class:`ProseNode` blocks with their line spans, stable ids
and content hashes. Nothing is interpreted beyond that block structure: this module neither
renders nor rewrites Markdown (the canonical writer emits ``Prose.source`` as it was read;
rendering is the targets' job).

Scope of the index, deliberately small — a CommonMark *subset* sufficient to locate blocks:
ATX headings (``##``..``######``; ``#`` opens a section, SPEC §2.1), fenced code blocks
(backticks or tildes), thematic breaks, ``>`` quotes, bullet and ordered lists (continuation
lines and nesting), GFM pipe tables, a lone image paragraph as a **figure**, and paragraphs.
Setext headings, indented code blocks, HTML blocks and link reference definitions are not
blocks of their own (they read as paragraphs): write a fence for code. A structure line
(``# ``, ``| … |``, a registered fence) is recognised by the *parser* after trimming indentation,
exactly as in 1.0, so an indented sample of one is still structure.
"""

import hashlib
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from .lexer import closes_code_fence, code_fence_open, split_lines
from .limits import TRUSTED_LIMITS, Limit, ParseLimits

#: CommonMark: a code fence may be indented by at most this many spaces.
MAX_FENCE_INDENT = 3

#: First characters of a node's text hashed for its identity (16 hex = 64 bits: a change detector, not a signature).
HASH_HEX_CHARS = 16

#: ``[text](target "title")`` and ``![alt](target "title")`` — the inline link / image shape.
_LINK_RE = re.compile(
    r"(?P<image>!?)\[(?P<text>[^\]\n]*)\]\(\s*(?:<(?P<angle>[^<>\n]*)>|(?P<bare>[^\s)]*))(?:\s+\"(?P<title>[^\"]*)\")?\s*\)"
)
#: ``<scheme:rest>`` autolink.
_AUTOLINK_RE = re.compile(r"<([A-Za-z][A-Za-z0-9+.-]*:[^<>\s]*)>")
#: A code span — blanked out before links are looked for inside text.
_CODE_SPAN_RE = re.compile(r"(`+)(.+?)\1")

_HEADING_RE = re.compile(r"^ {0,3}(#{2,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_HEADING_ID_RE = re.compile(r"[ \t]*\{#([^\s}]+)\}[ \t]*$")
_RULE_RE = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_QUOTE_RE = re.compile(r"^ {0,3}(>[> \t]*)")
_LIST_ITEM_RE = re.compile(r"^( *)(?:[-+*]|\d{1,9}[.)])(?:[ \t]+|$)")
_TABLE_SEPARATOR_RE = re.compile(r"^ {0,3}\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$")
_FIGURE_RE = re.compile(
    r"^[ \t]*!\[([^\]\n]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"([^\"]*)\")?\s*\)(?:[ \t]*\{#([^\s}]+)\})?[ \t]*$"
)

#: Spaces of indentation that make a list line a continuation of the item above it.
_LIST_CONTINUATION_INDENT = 2
#: Spaces of indentation per list nesting level.
_LIST_INDENT_STEP = 2


class ProseKind(StrEnum):
    """The block kinds the prose index distinguishes."""

    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST = "list"
    QUOTE = "quote"
    CODE = "code"
    TABLE = "table"
    FIGURE = "figure"
    RULE = "rule"


@dataclass(slots=True)
class ProseNode:
    """One block of prose: its kind, verbatim text and where it sits in the source.

    ``line`` / ``end_line`` are 1-based source lines (``0`` for prose built in memory). ``id`` is the
    explicit ``{#id}`` of a heading or figure until :func:`~bdutils_mdtyparse.ids.assign_ids` derives
    the rest. ``level`` is a heading's level, or the deepest nesting of a list or quote; ``info`` the
    info string of a code block, the target of a figure.
    """

    kind: ProseKind
    text: str
    line: int = 0
    end_line: int = 0
    level: int = 0
    id: str = ""
    info: str = ""
    unclosed: bool = False
    """A code block whose closing fence never came (it runs to the end of the text)."""

    @property
    def hash(self) -> str:
        """A short content hash of the node's text — what a preview diffs on."""
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()[:HASH_HEX_CHARS]

    @property
    def title(self) -> str:
        """A heading's text without its ``#`` markers and ``{#id}`` suffix ('' for any other kind)."""
        if self.kind is not ProseKind.HEADING:
            return ""
        match = _HEADING_RE.match(self.text)
        body = (match.group(2) or "") if match else ""
        return _HEADING_ID_RE.sub("", body).strip()


@dataclass(frozen=True, slots=True)
class Link:
    """One link, image or autolink found in prose, with where its target starts."""

    target: str
    text: str
    image: bool
    line: int
    col: int
    #: ``<url>`` — the text IS the target by definition, so text-quality checks skip it.
    autolink: bool = False


@dataclass(frozen=True, slots=True)
class Prose:
    """A run of prose, verbatim — the lines between two structure items, exactly as written.

    ``source`` is the text with line breaks normalised to LF and with blank lines at either end
    trimmed (interior blank lines are kept: they separate paragraphs and are content of code
    blocks); ``nodes`` is its block index. Only ``source`` takes part in equality — the index is
    derived and the positions say where it was read.
    """

    source: str
    nodes: tuple[ProseNode, ...] = field(default=(), compare=False, repr=False)
    line: int = field(default=0, compare=False)
    end_line: int = field(default=0, compare=False)

    @classmethod
    def from_lines(
        cls,
        lines: Sequence[str],
        numbers: Sequence[int] | None = None,
        *,
        limits: ParseLimits = TRUSTED_LIMITS,
        used_nodes: int = 0,
    ) -> Prose:
        """Prose of *lines*; *numbers* are their 1-based source lines (``None`` = built in memory).

        Blank lines at either end are trimmed. The lines need not be contiguous in the source —
        comment lines between them were dropped — which is why each carries its own number.
        """
        lo, hi = 0, len(lines)
        while lo < hi and not lines[lo].strip():
            lo += 1
        while hi > lo and not lines[hi - 1].strip():
            hi -= 1
        kept = lines[lo:hi]
        kept_numbers = numbers[lo:hi] if numbers is not None else None
        nodes = scan(kept, kept_numbers, limits=limits, used_nodes=used_nodes)
        first = kept_numbers[0] if kept_numbers else 0
        last = kept_numbers[-1] if kept_numbers else 0
        return cls("\n".join(kept), nodes, first, last)

    @classmethod
    def of(cls, source: str) -> Prose:
        """Prose built from text in memory (no source positions)."""
        return cls.from_lines(split_lines(source))


def scan(
    lines: Sequence[str],
    numbers: Sequence[int] | None = None,
    *,
    limits: ParseLimits = TRUSTED_LIMITS,
    used_nodes: int = 0,
) -> tuple[ProseNode, ...]:
    """Index *lines* (the verbatim lines of one prose run) into blocks.

    *numbers* are the 1-based source lines of *lines* (``None`` = unknown). *used_nodes* is how
    many nodes the document has already; the index stops with a :class:`LimitError` the moment the
    document passes ``prose_nodes`` (the check runs per node, so nothing past the bound is built).
    """
    nodes: list[ProseNode] = []
    n = len(lines)
    i = 0

    def at(index: int) -> int:
        return numbers[index] if numbers is not None else 0

    def add(node: ProseNode) -> None:
        nodes.append(node)
        limits.check(Limit.PROSE_NODES, used_nodes + len(nodes), line=node.line or None)

    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        fence = code_fence_open(line) if _indent(line) <= MAX_FENCE_INDENT else None
        if fence is not None:
            char, length, info = fence
            j = i + 1
            while j < n and not closes_code_fence(lines[j], char, length):
                j += 1
            closed = j < n
            end = j if closed else n - 1
            add(
                ProseNode(
                    ProseKind.CODE,
                    "\n".join(lines[i : end + 1]),
                    at(i),
                    at(end),
                    info=info,
                    unclosed=not closed,
                )
            )
            i = end + 1
            continue
        heading = _HEADING_RE.match(line)
        if heading is not None:
            body = heading.group(2) or ""
            explicit = _HEADING_ID_RE.search(body)
            add(
                ProseNode(
                    ProseKind.HEADING,
                    line,
                    at(i),
                    at(i),
                    level=len(heading.group(1)),
                    id=explicit.group(1) if explicit else "",
                )
            )
            i += 1
            continue
        if _RULE_RE.match(line):
            add(ProseNode(ProseKind.RULE, line, at(i), at(i)))
            i += 1
            continue
        quote = _QUOTE_RE.match(line)
        if quote is not None:
            j = i
            depth = 1
            while j < n and (found := _QUOTE_RE.match(lines[j])) is not None:
                depth = max(depth, found.group(1).count(">"))
                limits.check(Limit.LIST_DEPTH, depth, line=at(j) or None)
                j += 1
            add(ProseNode(ProseKind.QUOTE, "\n".join(lines[i:j]), at(i), at(j - 1), level=depth))
            i = j
            continue
        if _LIST_ITEM_RE.match(line):
            j, depth = _scan_list(lines, i, limits, numbers)
            add(ProseNode(ProseKind.LIST, "\n".join(lines[i:j]), at(i), at(j - 1), level=depth))
            i = j
            continue
        if (
            "|" in line
            and i + 1 < n
            and _TABLE_SEPARATOR_RE.match(lines[i + 1])
            and "|" in (line + lines[i + 1])
        ):
            j = i + 2
            while j < n and lines[j].strip() and "|" in lines[j]:
                j += 1
            add(ProseNode(ProseKind.TABLE, "\n".join(lines[i:j]), at(i), at(j - 1)))
            i = j
            continue
        j = i + 1
        while j < n and lines[j].strip() and not _starts_block(lines[j]):
            j += 1
        text = "\n".join(lines[i:j])
        figure = _FIGURE_RE.match(text) if j == i + 1 else None
        if figure is not None:
            add(
                ProseNode(
                    ProseKind.FIGURE, text, at(i), at(j - 1), id=figure.group(4) or "", info=figure.group(2)
                )
            )
        else:
            add(ProseNode(ProseKind.PARAGRAPH, text, at(i), at(j - 1)))
        i = j
    return tuple(nodes)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _starts_block(line: str) -> bool:
    """Whether *line* ends a paragraph by starting another block."""
    return bool(
        code_fence_open(line) is not None
        or _HEADING_RE.match(line)
        or _RULE_RE.match(line)
        or _QUOTE_RE.match(line)
        or _LIST_ITEM_RE.match(line)
    )


def _scan_list(
    lines: Sequence[str], start: int, limits: ParseLimits, numbers: Sequence[int] | None
) -> tuple[int, int]:
    """End (exclusive) and deepest nesting of the list beginning at *start*."""
    n = len(lines)
    j = start
    depth = 1
    while j < n:
        line = lines[j]
        item = _LIST_ITEM_RE.match(line)
        if item is not None:
            depth = max(depth, len(item.group(1)) // _LIST_INDENT_STEP + 1)
            limits.check(Limit.LIST_DEPTH, depth, line=(numbers[j] if numbers is not None else None))
            j += 1
            continue
        if not line.strip():
            # A blank line stays in the list only when an item or an indented continuation follows it.
            k = j
            while k < n and not lines[k].strip():
                k += 1
            if k < n and (_LIST_ITEM_RE.match(lines[k]) or _indent(lines[k]) >= _LIST_CONTINUATION_INDENT):
                j = k
                continue
            break
        if _indent(line) >= _LIST_CONTINUATION_INDENT or not _starts_block(line):
            j += 1  # a continuation line of the item above
            continue
        break
    return j, depth


def figure_parts(node: ProseNode) -> tuple[str, str, str]:
    """``(alt, target, caption)`` of a figure node ("" for any part it lacks)."""
    match = _FIGURE_RE.match(node.text) if node.kind is ProseKind.FIGURE else None
    if match is None:
        return "", "", ""
    return match.group(1), match.group(2), match.group(3) or ""


def iter_links(node: ProseNode) -> Iterator[Link]:
    """Every link, image and autolink in a node's text, outside code, with its source position.

    Code blocks and inline code spans are skipped: a URL inside them is text. Positions are
    1-based (``line`` 0 when the node was built in memory); ``col`` is where the target starts.
    """
    if node.kind is ProseKind.CODE:
        return
    for offset, raw in enumerate(node.text.split("\n")):
        line = _blank_code_spans(raw)
        number = node.line + offset if node.line else 0
        for match in _LINK_RE.finditer(line):
            group = "angle" if match.group("angle") is not None else "bare"
            yield Link(
                match.group(group),
                match.group("text"),
                bool(match.group("image")),
                number,
                match.start(group) + 1,
            )
        for match in _AUTOLINK_RE.finditer(line):
            yield Link(
                target=match.group(1),
                text=match.group(1),
                image=False,
                line=number,
                col=match.start(1) + 1,
                autolink=True,
            )


def _blank_code_spans(line: str) -> str:
    """*line* with every inline code span replaced by spaces (same length, so columns stay true)."""
    return _CODE_SPAN_RE.sub(lambda m: " " * len(m.group(0)), line)


__all__ = ["HASH_HEX_CHARS", "Link", "Prose", "ProseKind", "ProseNode", "figure_parts", "iter_links", "scan"]
