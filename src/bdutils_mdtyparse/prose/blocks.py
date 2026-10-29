"""Prose block parser: paragraphs, ATX headings, fenced code, quotes, lists, tables, rules.

Line-oriented and recursive over containers (quote, list item) with a depth cap.  A list item continues only through indented
lines (an unindented line after a list ends it, as the platform's legacy renderer does).  Not supported, by design:
setext headings, indented code, HTML blocks (raw HTML is escaped as paragraph text), reference-style links,
footnotes, task lists, hard-wrapped table cells.
"""

import re
from dataclasses import dataclass

from ..language.limits import Limit
from .context import Ctx
from .dom import HEADINGS, Attr, Element, Tag
from .inline import parse_inline

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*([^\n]*)$")
_ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_HR = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_QUOTE_LINE = re.compile(r"^ {0,3}> ?(.*)$")
_ORDERED = re.compile(r"^( {0,3})(\d{1,9})([.)])[ \t]+(.*)$")
_DELIMITER_CELL = re.compile(r"^:?-+:?$")
_MAX_ITEM_GAP = 4
_TAB = 4
_ALIGN_CENTER = "center"
_ALIGN_LEFT = "left"
_ALIGN_RIGHT = "right"


@dataclass(frozen=True, slots=True)
class _Item:
    indent: int
    ordered: bool
    number: int
    width: int  # columns from the line start to the item's content
    content: str


class BlockParser:
    """Parses a list of lines into block elements for one document."""

    def __init__(self, ctx: Ctx) -> None:
        self._ctx = ctx
        bullets = "".join(re.escape(b) for b in ctx.profile.lists.bullets)
        self._bullet = re.compile(rf"^( {{0,3}})([{bullets}])([ \t]+)(.*)$")
        language = ctx.profile.code
        self._language = re.compile(language.language_pattern)
        self._language_prefix = language.language_class_prefix

    # ── entry ───────────────────────────────────────────────────────────────────────────────────────────────────

    def parse(self, lines: list[str], depth: int = 0) -> list[Element]:
        self._ctx.limits.check(Limit.LIST_DEPTH, depth)
        ctx = self._ctx
        out: list[Element] = []
        i, n = 0, len(lines)
        while i < n:
            ctx.budget.tick()
            line = lines[i]
            if not line.strip():
                i += 1
                continue
            if fence := self._fence(line):
                block, i = self._code(lines, i, fence)
            elif heading := _ATX.match(line):
                block, i = self._heading(heading), i + 1
            elif _HR.match(line):
                block, i = ctx.mk(Tag.HR), i + 1
            elif _QUOTE_LINE.match(line):
                block, i = self._quote(lines, i, depth)
            elif item := self._item(line):
                block, i = self._list(lines, i, depth, item)
            elif self._table_head(lines, i):
                block, i = self._table(lines, i)
            else:
                block, i = self._paragraph(lines, i)
            out.append(block)
        return out

    # ── line classification ─────────────────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _fence(line: str) -> tuple[str, str] | None:
        match = _FENCE.match(line)
        if match is None:
            return None
        marker, info = match.group(1), match.group(2).strip()
        if marker[0] == "`" and "`" in info:
            return None
        return marker, info

    def _item(self, line: str) -> _Item | None:
        """The list item a line starts, or ``None``.  A rule line (``- - -``) is never an item."""
        if _HR.match(line):
            return None
        match = self._bullet.match(line)
        if match:
            indent, gap, content = len(match.group(1)), match.group(3), match.group(4)
            return _Item(indent, False, 0, indent + 1 + _item_gap(gap, content), content)
        match = _ORDERED.match(line)
        if match:
            indent, number, marker = len(match.group(1)), int(match.group(2)), match.group(3)
            content = match.group(4)
            gap = line[indent + len(match.group(2)) + len(marker) : len(line) - len(content)]
            width = indent + len(match.group(2)) + len(marker) + _item_gap(gap, content)
            return _Item(indent, True, number, width, content)
        return None

    def _table_head(self, lines: list[str], i: int) -> bool:
        if i + 1 >= len(lines) or "|" not in lines[i] or "|" not in lines[i + 1]:
            return False
        delimiter = _split_row(lines[i + 1])
        return all(_DELIMITER_CELL.match(c) for c in delimiter) and len(delimiter) == len(
            _split_row(lines[i])
        )

    def _interrupts(self, lines: list[str], i: int) -> bool:
        line = lines[i]
        if self._fence(line) or _ATX.match(line) or _HR.match(line) or _QUOTE_LINE.match(line):
            return True
        item = self._item(line)
        if item is not None and item.content and (not item.ordered or item.number == 1):
            return True
        return self._table_head(lines, i)

    # ── blocks ──────────────────────────────────────────────────────────────────────────────────────────────────

    def _heading(self, match: re.Match[str]) -> Element:
        level = min(len(match.group(1)) + self._ctx.options.heading_offset, len(HEADINGS))
        content = (match.group(2) or "").strip()
        return self._ctx.mk(HEADINGS[level - 1], parse_inline(content, self._ctx))

    def _code(self, lines: list[str], i: int, fence: tuple[str, str]) -> tuple[Element, int]:
        marker, info = fence
        body: list[str] = []
        i += 1
        closing = re.compile(rf"^ {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}[ \t]*$")
        while i < len(lines):
            self._ctx.budget.tick()
            if closing.match(lines[i]):
                i += 1
                break
            body.append(lines[i])
            i += 1
        text = "\n".join(body) + ("\n" if body else "")
        language = info.split(None, 1)[0] if info else ""
        attrs = (
            {Attr.CLASS: f"{self._language_prefix}{language}"}
            if language and self._language.match(language)
            else {}
        )
        code = self._ctx.mk(Tag.CODE, [text], **attrs)
        return self._ctx.mk(Tag.PRE, [code]), i

    def _quote(self, lines: list[str], i: int, depth: int) -> tuple[Element, int]:
        inner: list[str] = []
        while i < len(lines):
            self._ctx.budget.tick()
            match = _QUOTE_LINE.match(lines[i])
            if match:
                inner.append(match.group(1))
            elif lines[i].strip() and inner and inner[-1].strip() and not self._interrupts(lines, i):
                inner.append(lines[i].lstrip())  # lazy continuation of the quoted paragraph
            else:
                break
            i += 1
        return self._ctx.mk(Tag.BLOCKQUOTE, self.parse(inner, depth + 1)), i

    def _paragraph(self, lines: list[str], i: int) -> tuple[Element, int]:
        text = [lines[i].lstrip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not self._interrupts(lines, i):
            self._ctx.budget.tick()
            text.append(lines[i].lstrip())
            i += 1
        return self._ctx.mk(Tag.P, parse_inline("\n".join(text), self._ctx)), i

    # ── lists ───────────────────────────────────────────────────────────────────────────────────────────────────

    def _list(self, lines: list[str], i: int, depth: int, first: _Item) -> tuple[Element, int]:
        bodies: list[list[Element]] = []
        loose = False
        n = len(lines)
        while i < n:
            item = self._item(lines[i])
            if item is None or item.ordered != first.ordered:
                break
            item_lines, i = self._collect_item(lines, i, item)
            bodies.append(self.parse(item_lines, depth + 1))
            skipped = i
            while skipped < n and not lines[skipped].strip():
                skipped += 1
            sibling = self._item(lines[skipped]) if skipped < n else None
            if sibling is not None and sibling.ordered == first.ordered and skipped > i:
                loose = True
                i = skipped
        loose = loose or any(sum(1 for b in body if b.tag is Tag.P) > 1 for body in bodies)
        ctx = self._ctx
        entries = [ctx.mk(Tag.LI, _item_children(body, loose=loose)) for body in bodies]
        if first.ordered:
            attrs = {Attr.START: str(first.number)} if first.number != 1 else {}
            return ctx.mk(Tag.OL, entries, **attrs), i
        return ctx.mk(Tag.UL, entries), i

    def _collect_item(self, lines: list[str], i: int, item: _Item) -> tuple[list[str], int]:
        body = [item.content]
        n = len(lines)
        i += 1
        while i < n:
            self._ctx.budget.tick()
            line = lines[i]
            if not line.strip():
                j = i + 1
                while j < n and not lines[j].strip():
                    j += 1
                if j < n and _indent(lines[j]) >= item.width:
                    body.extend([""] * (j - i))
                    i = j
                    continue
                break
            if _indent(line) < item.width:
                break  # no lazy continuation: copy that follows a list without a blank line is a new paragraph
            body.append(line[item.width :])
            i += 1
        return body, i

    # ── tables ──────────────────────────────────────────────────────────────────────────────────────────────────

    def _table(self, lines: list[str], i: int) -> tuple[Element, int]:
        ctx = self._ctx
        header = _split_row(lines[i])
        aligns = [_alignment(cell) for cell in _split_row(lines[i + 1])]
        rows: list[list[str]] = []
        i += 2
        while i < len(lines) and lines[i].strip() and "|" in lines[i] and not self._breaks_table(lines[i]):
            rows.append(_normalise_row(_split_row(lines[i]), len(header)))
            i += 1
        cells = len(header) * (1 + len(rows))
        ctx.limits.check(Limit.TABLE_CELLS, cells)

        def make_row(texts: list[str], cell_tag: Tag) -> Element:
            built = []
            for text, align in zip(texts, aligns, strict=True):
                attrs = {Attr.ALIGN: align} if align else {}
                built.append(ctx.mk(cell_tag, parse_inline(text, ctx), **attrs))
            return ctx.mk(Tag.TR, built)

        sections = [ctx.mk(Tag.THEAD, [make_row(header, Tag.TH)])]
        if rows:
            sections.append(ctx.mk(Tag.TBODY, [make_row(r, Tag.TD) for r in rows]))
        return ctx.mk(Tag.TABLE, sections), i

    def _breaks_table(self, line: str) -> bool:
        return bool(self._fence(line) or _ATX.match(line) or _HR.match(line) or _QUOTE_LINE.match(line))


def _item_gap(gap: str, content: str) -> int:
    """Columns between the marker and the content: 1-4 spaces count as written, anything else (or none) as one."""
    return len(gap) if content and 1 <= len(gap) <= _MAX_ITEM_GAP else 1


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _item_children(body: list[Element], *, loose: bool) -> list[Element | str]:
    """A tight item shows its paragraphs' text directly; a loose one keeps the paragraph elements."""
    if loose:
        return list(body)
    out: list[Element | str] = []
    for block in body:
        if block.tag is Tag.P:
            out.extend(block.children)
        else:
            out.append(block)
    return out


def _split_row(line: str) -> list[str]:
    """Cells of a pipe-table row: unescaped pipes split, a ``\\|`` is a literal pipe, outer pipes are optional."""
    text = line.strip()
    cells: list[str] = []
    current: list[str] = []
    i = 0
    while i < len(text):
        char = text[i]
        if char == "\\" and text[i + 1 : i + 2] == "|":
            current.append("|")
            i += 2
            continue
        if char == "|":
            cells.append("".join(current))
            current = []
        else:
            current.append(char)
        i += 1
    cells.append("".join(current))
    if text.startswith("|"):
        cells = cells[1:]
    if text.endswith("|") and not text.endswith("\\|") and cells:
        cells = cells[:-1]
    return [cell.strip() for cell in cells]


def _normalise_row(cells: list[str], width: int) -> list[str]:
    return (cells + [""] * width)[:width]


def _alignment(cell: str) -> str:
    left, right = cell.startswith(":"), cell.endswith(":")
    if left and right:
        return _ALIGN_CENTER
    if left:
        return _ALIGN_LEFT
    if right:
        return _ALIGN_RIGHT
    return ""
