"""Prose inline parser: escapes, code spans, emphasis, links, images, autolinks, line breaks.

A CommonMark-style two-phase parse: a scan builds a flat item list (text, finished nodes, delimiter runs, bracket
markers), links and images close brackets as they are met, and emphasis is resolved with the delimiter-stack
algorithm (rule of three included).  Raw HTML is never recognised: a ``<`` that is not an autolink is text, escaped
by the serializer.  Every loop ticks a work budget, so pathological input raises instead of hanging.
"""

import re
import string
import unicodedata
from bisect import bisect_left
from dataclasses import dataclass

from ..codes import Code
from ..language.limits import Limit
from .context import Ctx, ImageMode, SoftBreak
from .dom import Attr, Element, Tag, text_content
from .text import url_scheme

_SPECIAL = re.compile(r"[\\`<*_~\[\]!\n]")
_BACKTICKS = re.compile(r"`+")
_ASCII_PUNCTUATION = frozenset(string.punctuation)
_EMPHASIS_CHARS = frozenset("*_~")
_STRIKE_RUN = 2
_ANGLE = chr(0x3C)  # the character that opens an autolink or (never rendered) raw HTML

_AUTOLINK_URI = re.compile(r"<([A-Za-z][A-Za-z0-9+.-]{1,31}:[^\s<>]{0,2048})>")
_AUTOLINK_EMAIL = re.compile(
    r"<([A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,8})>"
)
_RAW_HTML_START = re.compile(r"[A-Za-z/!?]")
_LINK_TAIL = re.compile(
    r"""\(\s*(?:<([^<>\n]*)>|((?:[^\s()\\]|\\.|\((?:[^\s()\\]|\\.)*\))*))"""
    r"""(?:\s+(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|\(((?:[^()\\]|\\.)*)\)))?\s*\)""",
    re.DOTALL,
)
_ESCAPE = re.compile(r"\\([!-/:-@\[-`{-~])")
_BARE = re.compile(
    r"(?P<url>(?<![A-Za-z0-9])https?://[^\s<>]+)"
    r"|(?P<mail>(?<![\w.+-])[\w.+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,8})"
)


@dataclass(slots=True)
class _Delim:
    char: str
    count: int
    orig: int
    can_open: bool
    can_close: bool


@dataclass(slots=True)
class _Bracket:
    image: bool
    index: int
    active: bool = True

    @property
    def literal(self) -> str:
        return "![" if self.image else "["


type _Item = str | Element | _Delim | _Bracket


def parse_inline(text: str, ctx: Ctx) -> list[Element | str]:
    """Inline nodes of one paragraph, heading or table cell."""
    ctx.limits.check(Limit.BLOCK_CHARS, len(text))
    nodes = _finish(_scan(text, ctx), ctx)
    return _autolink(nodes, ctx) if ctx.options.autolink else nodes


# ── scan ─────────────────────────────────────────────────────────────────────────────────────────────────────────


def _is_punct(char: str) -> bool:
    return char in _ASCII_PUNCTUATION or unicodedata.category(char).startswith("P")


def _flanking(text: str, start: int, end: int, char: str) -> tuple[bool, bool]:
    """(can_open, can_close) of the delimiter run ``text[start:end]``."""
    before = text[start - 1] if start > 0 else " "
    after = text[end] if end < len(text) else " "
    before_space, after_space = before.isspace(), after.isspace()
    before_punct, after_punct = _is_punct(before), _is_punct(after)
    left = not after_space and (not after_punct or before_space or before_punct)
    right = not before_space and (not before_punct or after_space or after_punct)
    if char == "_":
        return left and (not right or before_punct), right and (not left or after_punct)
    return left, right


def _backtick_index(text: str) -> dict[int, list[int]]:
    runs: dict[int, list[int]] = {}
    for match in _BACKTICKS.finditer(text):
        runs.setdefault(match.end() - match.start(), []).append(match.start())
    return runs


def _scan(text: str, ctx: Ctx) -> list[_Item]:
    items: list[_Item] = []
    buf: list[str] = []
    brackets: list[_Bracket] = []
    backticks = _backtick_index(text) if "`" in text else {}
    n = len(text)
    i = 0

    def flush() -> None:
        if buf:
            items.append("".join(buf))
            buf.clear()

    while i < n:
        ctx.budget.tick()
        found = _SPECIAL.search(text, i)
        if found is None:
            buf.append(text[i:])
            break
        if found.start() > i:
            buf.append(text[i : found.start()])
            i = found.start()
        char = text[i]
        if char == "\\":
            i = _on_backslash(text, i, buf, items, flush, ctx)
        elif char == "`":
            i = _on_backtick(text, i, buf, items, flush, backticks, ctx)
        elif char == _ANGLE:
            i = _on_angle(text, i, buf, items, flush, ctx)
        elif char in _EMPHASIS_CHARS:
            i = _on_delimiter(text, i, buf, items, flush)
        elif char == "[" or (char == "!" and text[i + 1 : i + 2] == "["):
            flush()
            bracket = _Bracket(image=char == "!", index=len(items))
            items.append(bracket)
            brackets.append(bracket)
            i += 2 if char == "!" else 1
        elif char == "]":
            i = _on_close_bracket(text, i, buf, items, flush, brackets, ctx)
        elif char == "\n":
            i = _on_newline(text, i, buf, items, flush, ctx)
        else:  # a lone "!"
            buf.append(char)
            i += 1
    flush()
    return items


def _on_backslash(text: str, i: int, buf: list[str], items: list[_Item], flush, ctx: Ctx) -> int:
    after = text[i + 1 : i + 2]
    if after == "\n":
        flush()
        items.append(ctx.mk(Tag.BR))
        return _skip_indent(text, i + 2)
    if after and after in _ASCII_PUNCTUATION:
        buf.append(after)
        return i + 2
    buf.append("\\")
    return i + 1


def _skip_indent(text: str, i: int) -> int:
    while i < len(text) and text[i] in " \t":
        i += 1
    return i


def _on_newline(text: str, i: int, buf: list[str], items: list[_Item], flush, ctx: Ctx) -> int:
    joined = "".join(buf)
    stripped = joined.rstrip(" ")
    hard = len(joined) - len(stripped) >= 2
    buf.clear()
    if stripped:
        buf.append(stripped)
    if hard or ctx.options.soft_breaks is SoftBreak.BR:
        flush()
        items.append(ctx.mk(Tag.BR))
    else:
        buf.append(" ")
    return _skip_indent(text, i + 1)


def _on_backtick(
    text: str, i: int, buf: list[str], items: list[_Item], flush, backticks: dict[int, list[int]], ctx: Ctx
) -> int:
    end = i
    while end < len(text) and text[end] == "`":
        end += 1
    width = end - i
    starts = backticks.get(width, [])
    pos = bisect_left(starts, end)
    if pos >= len(starts):
        buf.append(text[i:end])
        return end
    close = starts[pos]
    content = text[end:close].replace("\n", " ")
    if len(content) > 2 and content[0] == " " and content[-1] == " " and content.strip(" "):
        content = content[1:-1]
    flush()
    items.append(ctx.mk(Tag.CODE, [content]))
    return close + width


def _on_angle(text: str, i: int, buf: list[str], items: list[_Item], flush, ctx: Ctx) -> int:
    match = _AUTOLINK_URI.match(text, i)
    if match:
        url = match.group(1)
        scheme = url_scheme(url)
        if scheme in ctx.profile.links.schemes:
            flush()
            items.append(ctx.mk(Tag.A, [url], href=url))
        else:
            ctx.warn(
                Code.PROSE_LINK_SCHEME.value, f"autolink with scheme {scheme!r} is not allowed; kept as text"
            )
            buf.append(match.group(0))
        return match.end()
    match = _AUTOLINK_EMAIL.match(text, i)
    if match:
        address = match.group(1)
        flush()
        items.append(ctx.mk(Tag.A, [address], href=f"{ctx.profile.links.email_scheme}:{address}"))
        return match.end()
    if _RAW_HTML_START.match(text, i + 1):
        ctx.raw_html += 1
    buf.append(text[i])
    return i + 1


def _on_delimiter(text: str, i: int, buf: list[str], items: list[_Item], flush) -> int:
    char = text[i]
    end = i
    while end < len(text) and text[end] == char:
        end += 1
    width = end - i
    can_open, can_close = _flanking(text, i, end, char)
    if (char == "~" and width != _STRIKE_RUN) or not (can_open or can_close):
        buf.append(text[i:end])
        return end
    flush()
    items.append(_Delim(char, width, width, can_open, can_close))
    return end


def _on_close_bracket(
    text: str, i: int, buf: list[str], items: list[_Item], flush, brackets: list[_Bracket], ctx: Ctx
) -> int:
    flush()
    if not brackets:
        buf.append("]")
        return i + 1
    opener = brackets[-1]
    tail = _link_tail(text, i + 1, ctx) if opener.active else None
    if tail is None:
        brackets.pop()
        items[opener.index] = opener.literal
        buf.append("]")
        return i + 1
    destination, title, end = tail
    children = _finish(items[opener.index + 1 :], ctx)
    del items[opener.index :]
    brackets.pop()
    if opener.image:
        items.extend(_image(children, destination, title, ctx))
    else:
        items.extend(_link(children, destination, title, ctx))
        for earlier in brackets:
            if not earlier.image:
                earlier.active = False
    return end


def _link_tail(text: str, pos: int, ctx: Ctx) -> tuple[str, str, int] | None:
    if text[pos : pos + 1] != "(":
        return None
    ctx.budget.tick(8)
    match = _LINK_TAIL.match(text, pos, min(len(text), pos + ctx.limits.link_chars + 64))
    if match is None:
        return None
    destination = match.group(1) if match.group(1) is not None else (match.group(2) or "")
    title = next((g for g in match.group(3, 4, 5) if g is not None), "")
    return _ESCAPE.sub(r"\1", destination), _ESCAPE.sub(r"\1", title), match.end()


def _link(children: list[Element | str], destination: str, title: str, ctx: Ctx) -> list[Element | str]:
    scheme = url_scheme(destination)
    allowed = (scheme in ctx.profile.links.schemes) if scheme else ctx.options.allow_relative_links
    if not allowed or len(destination) > ctx.limits.link_chars:
        shown = f"scheme {scheme!r}" if scheme else "relative target"
        ctx.warn(Code.PROSE_LINK_SCHEME.value, f"link with {shown} is not allowed; rendered as text")
        return list(children)
    attrs = {Attr.HREF: destination}
    if title:
        attrs[Attr.TITLE] = title
    return [ctx.mk(Tag.A, children, **attrs)]


def _image(children: list[Element | str], destination: str, title: str, ctx: Ctx) -> list[Element | str]:
    alt = text_content(children)
    scheme = url_scheme(destination)
    if ctx.options.images is ImageMode.KEEP and scheme in ctx.profile.images.schemes:
        attrs = {Attr.SRC: destination, Attr.ALT: alt}
        if title:
            attrs[Attr.TITLE] = title
        return [ctx.mk(Tag.IMG, **attrs)]
    if ctx.options.images is ImageMode.KEEP:
        ctx.warn(
            Code.PROSE_IMAGE_REFUSED.value,
            f"image with scheme {scheme!r} is not allowed; rendered as alt text",
        )
    return [alt] if alt else []


# ── emphasis ─────────────────────────────────────────────────────────────────────────────────────────────────────


def _odd_match(opener: _Delim, closer: _Delim) -> bool:
    """CommonMark's rule of three: runs whose lengths sum to a multiple of 3 do not pair unless both are."""
    return (
        (opener.can_close or closer.can_open)
        and (opener.orig + closer.orig) % 3 == 0
        and not (opener.orig % 3 == 0 and closer.orig % 3 == 0)
    )


def _literal(item: _Item) -> Element | str:
    if isinstance(item, _Delim):
        return item.char * item.count
    if isinstance(item, _Bracket):
        return item.literal
    return item


def _merge(items: list[_Item]) -> list[Element | str]:
    """Literalise leftovers and join adjacent text."""
    out: list[Element | str] = []
    for item in items:
        node = _literal(item)
        if isinstance(node, str):
            if not node:
                continue
            if out and isinstance(out[-1], str):
                out[-1] += node
                continue
        out.append(node)
    return out


def _finish(items: list[_Item], ctx: Ctx) -> list[Element | str]:
    return _merge(_process_emphasis(items, ctx))


def _process_emphasis(items: list[_Item], ctx: Ctx) -> list[_Item]:
    i = 0
    while i < len(items):
        ctx.budget.tick()
        closer = items[i]
        if not (isinstance(closer, _Delim) and closer.can_close and closer.count > 0):
            i += 1
            continue
        located = _find_opener(items, i, closer, ctx)
        if located is None:
            i += 1
            continue
        found, opener = located
        if closer.char == "~":
            use = 2
            tag = Tag.DEL
        else:
            use = 2 if opener.count >= 2 and closer.count >= 2 else 1
            tag = Tag.STRONG if use == 2 else Tag.EM
        wrapper = ctx.mk(tag, _merge(items[found + 1 : i]))
        ctx.limits.check(Limit.NESTING_DEPTH, wrapper.depth)
        opener.count -= use
        closer.count -= use
        items[found + 1 : i] = [wrapper]
        i = found + 2
        if opener.count == 0:
            del items[found]
            i -= 1
        if closer.count == 0:
            del items[i]
    return items


def _find_opener(items: list[_Item], at: int, closer: _Delim, ctx: Ctx) -> tuple[int, _Delim] | None:
    for j in range(at - 1, -1, -1):
        ctx.budget.tick()
        candidate = items[j]
        if (
            isinstance(candidate, _Delim)
            and candidate.char == closer.char
            and candidate.can_open
            and candidate.count > 0
            and not _odd_match(candidate, closer)
            and (closer.char != "~" or (candidate.count >= _STRIKE_RUN and closer.count >= _STRIKE_RUN))
        ):
            return j, candidate
    return None


# ── bare autolinks ──────────────────────────────────────────────────────────────────────────────────────────────


def _autolink(nodes: list[Element | str], ctx: Ctx) -> list[Element | str]:
    out: list[Element | str] = []
    for node in nodes:
        if isinstance(node, str):
            out.extend(_split_bare(node, ctx))
        elif node.tag in (Tag.A, Tag.CODE):
            out.append(node)
        else:
            node.children = _autolink(node.children, ctx)
            out.append(node)
    return out


def _trim_url(url: str, punctuation: str) -> str:
    while url:
        if url[-1] in punctuation or (url[-1] == ")" and url.count(")") > url.count("(")):
            url = url[:-1]
        else:
            break
    return url


def _split_bare(text: str, ctx: Ctx) -> list[Element | str]:
    if "://" not in text and "@" not in text:
        return [text]
    out: list[Element | str] = []
    last = 0
    links = ctx.profile.links
    for match in _BARE.finditer(text):
        ctx.budget.tick()
        if match.group("url"):
            url = _trim_url(match.group("url"), links.trailing_punctuation)
            if len(url) > ctx.limits.link_chars or url_scheme(url) not in links.schemes:
                continue
            href, end = url, match.start() + len(url)
        else:
            href, end = f"{links.email_scheme}:{match.group('mail')}", match.end()
        if match.start() > last:
            out.append(text[last : match.start()])
        out.append(ctx.mk(Tag.A, [text[match.start() : end]], href=href))
        last = end
    if last < len(text):
        out.append(text[last:])
    return out
