"""A tiny element tree and the one serializer that writes markup syntax.

The markdown renderer builds :class:`Element` nodes from named tags and attributes (no markup string literals
anywhere else in the package) and :func:`serialize` turns them into HTML: text and attribute values are escaped
here, void elements have no closing tag, attribute order is insertion order, so the output is deterministic.
"""

import html
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum


class Tag(StrEnum):
    """The tag names this package emits — plus the two a caller may build with the same serializer
    (:mod:`~bdutils_mdtyparse.plugins.std.prose_html` renders a figure placeholder this way)."""

    A = "a"
    BLOCKQUOTE = "blockquote"
    BODY = "body"
    BR = "br"
    CODE = "code"
    DEL = "del"
    EM = "em"
    FIGCAPTION = "figcaption"
    FIGURE = "figure"
    H1 = "h1"
    H2 = "h2"
    H3 = "h3"
    H4 = "h4"
    H5 = "h5"
    H6 = "h6"
    HEAD = "head"
    HR = "hr"
    HTML = "html"
    IMG = "img"
    LI = "li"
    META = "meta"
    OL = "ol"
    P = "p"
    PRE = "pre"
    STRONG = "strong"
    TABLE = "table"
    TBODY = "tbody"
    TD = "td"
    TH = "th"
    THEAD = "thead"
    TITLE = "title"
    TR = "tr"
    UL = "ul"


class Attr(StrEnum):
    ALIGN = "align"
    ALT = "alt"
    CHARSET = "charset"
    CLASS = "class"
    HREF = "href"
    ID = "id"
    LANG = "lang"
    SRC = "src"
    START = "start"
    TITLE = "title"


class Raw(str):
    """Already-serialized markup, written verbatim (only for a fragment this module produced)."""


HEADINGS = (Tag.H1, Tag.H2, Tag.H3, Tag.H4, Tag.H5, Tag.H6)
VOID_TAGS = frozenset({Tag.BR, Tag.HR, Tag.IMG, Tag.META})

_TAG_OPEN = "<"
_TAG_CLOSE = ">"
_END_OPEN = "</"
_ATTR_QUOTE = '"'


@dataclass(slots=True)
class Element:
    """One element: a tag, ordered attributes and children (``str`` text or nested elements)."""

    tag: Tag
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[Element | str] = field(default_factory=list)
    #: 1 + the deepest child; kept up to date by :func:`element` so a depth cap costs nothing extra.
    depth: int = 1


def tag_label(name: str) -> str:
    """How a diagnostic names an element (``<script>``); never part of rendered output."""
    return f"{_TAG_OPEN}{name}{_TAG_CLOSE}"


def element(tag: Tag, children: Iterable[Element | str] = (), **attrs: str) -> Element:
    """Build an element, computing its depth from its children."""
    kids = [c for c in children if not (isinstance(c, str) and not c)]
    depth = 1 + max((c.depth for c in kids if isinstance(c, Element)), default=0)
    return Element(tag, dict(attrs), kids, depth)


def serialize(nodes: Iterable[Element | str]) -> str:
    """HTML text of ``nodes`` (compact: no whitespace is added between elements)."""
    out: list[str] = []
    for node in nodes:
        _write(node, out)
    return "".join(out)


def _write(node: Element | str, out: list[str]) -> None:
    if isinstance(node, Raw):
        out.append(str(node))
        return
    if isinstance(node, str):
        out.append(html.escape(node, quote=False))
        return
    out.append(_TAG_OPEN + node.tag)
    for name, value in node.attrs.items():
        out.append(f" {name}={_ATTR_QUOTE}{html.escape(value, quote=True)}{_ATTR_QUOTE}")
    out.append(_TAG_CLOSE)
    if node.tag in VOID_TAGS:
        return
    for child in node.children:
        _write(child, out)
    out.append(f"{_END_OPEN}{node.tag}{_TAG_CLOSE}")


def text_content(nodes: Iterable[Element | str]) -> str:
    """The concatenated text of ``nodes`` (what a reader sees, markup dropped)."""
    parts: list[str] = []
    stack: list[Element | str] = list(reversed(list(nodes)))
    while stack:
        node = stack.pop()
        if isinstance(node, str):
            parts.append(node)
        else:
            stack.extend(reversed(node.children))
    return "".join(parts)
