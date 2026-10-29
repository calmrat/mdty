"""Prose to an HTML fragment: the subset the platform's copy uses, plus tables, lists, links, emphasis, code.

``to_html`` is pure and deterministic.  Raw HTML in the source is never passed through: every ``<`` and
``&`` is text and is escaped (a warning counts the occurrences).  Links and images are restricted to the
profile's schemes (``javascript:`` and ``data:`` links render as their text).  Supported: paragraphs (a
newline is a line break by default), ``#`` headings with an offset, ``*em*``/``_em_``, ``**strong**``,
``~~del~~``, `code spans`, fenced code, ``> quotes``, ``-``/``*``/``+``/bullet and ``1.`` lists (nested,
tight or loose), ``---`` rules, pipe tables with alignment, ``[label](url "title")`` links,
``<https://...>`` autolinks, bare URL / email autolinks, backslash escapes and hard breaks.

Moved here from docsparse's ``htmlkit`` (plan §43 MD-P2): the platform depends on mdtyparse, never the
other way round, so the engine and its bounds (:class:`~bdutils_mdtyparse.language.limits.ParseLimits`)
live where the prose model does.  Output bytes are unchanged — docsparse's goldens pin them.
"""

from dataclasses import dataclass

from ..codes import Code, Severity
from ..exceptions import LimitError
from ..language.issue import Issue
from ..language.limits import TRUSTED_LIMITS, Limit, ParseLimits
from .blocks import BlockParser
from .context import Ctx, ImageMode, ProseOptions, SoftBreak, WorkBudget
from .dom import Attr, Element, Raw, Tag, element, serialize
from .profile import ProseProfile, default_profile
from .text import BOM, clean_text

__all__ = [
    "ImageMode",
    "ProseFragment",
    "ProseOptions",
    "SoftBreak",
    "to_html",
    "wrap_document",
]


@dataclass(frozen=True, slots=True)
class ProseFragment:
    """The rendered fragment, its elements and what was neutralised on the way.

    ``html`` is ``serialize(elements)`` — one rendering, two views of it: a caller that must add attributes
    of its own (a document layer's node ids, an anchor) sets them on the element and serializes, instead of
    editing rendered text.
    """

    html: str
    warnings: tuple[Issue, ...] = ()
    elements: tuple[Element, ...] = ()


def _check_input_size(text: str, limits: ParseLimits, *, what: str) -> None:
    """Refuse an input larger than ``source_bytes`` (UTF-8) before any parsing."""
    # A str of n characters is at most 4n bytes, so most inputs skip the encode.
    if len(text) * 4 <= limits.source_bytes:
        return
    size = len(text.encode("utf-8", "replace"))
    if size > limits.source_bytes:
        raise LimitError(Limit.SOURCE_BYTES.value, limits.source_bytes, size)


def to_html(
    markdown: str,
    *,
    options: ProseOptions | None = None,
    limits: ParseLimits | None = None,
    profile: ProseProfile | None = None,
) -> ProseFragment:
    """Render ``markdown`` to an HTML fragment (no ``html``/``body`` wrapper).

    Raises :class:`~bdutils_mdtyparse.exceptions.LimitError` for input over a bound; never raises for
    malformed markdown (it is text).
    """
    limits = limits or TRUSTED_LIMITS
    _check_input_size(markdown, limits, what="markdown")
    ctx = Ctx(options or ProseOptions(), profile or default_profile(), limits, WorkBudget(limits))
    source, replaced = clean_text(markdown.removeprefix(BOM))
    if replaced:
        ctx.warn(Code.PROSE_CONTROL_CHARS.value, f"{replaced} unrepresentable character(s) were replaced")
    lines = [line.expandtabs(4) for line in source.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    blocks = BlockParser(ctx).parse(lines)
    if ctx.raw_html:
        ctx.warnings.append(
            Issue(
                severity=Severity.WARNING.value,
                dataset=None,
                column=None,
                row=None,
                message=f"raw HTML in the source was escaped ({ctx.raw_html} occurrence(s))",
                code=Code.PROSE_RAW_HTML.value,
            )
        )
    rendered = serialize(blocks)
    if len(rendered) > limits.render_bytes:
        raise LimitError(Limit.RENDER_BYTES.value, limits.render_bytes, len(rendered))
    return ProseFragment(rendered, tuple(ctx.warnings), tuple(blocks))


def wrap_document(
    fragment: str, *, title: str = "", lang: str = "en", profile: ProseProfile | None = None
) -> str:
    """A standalone HTML document around an already-rendered ``fragment`` (the fragment is inserted verbatim)."""
    document = (profile or default_profile()).document
    head = element(Tag.HEAD, [element(Tag.META, **{Attr.CHARSET: document.charset})])
    if title:
        head.children.append(element(Tag.TITLE, [title]))
    body = element(Tag.BODY, [Raw(fragment)])
    return f"{document.doctype}\n{serialize([element(Tag.HTML, [head, body], **{Attr.LANG: lang})])}\n"
