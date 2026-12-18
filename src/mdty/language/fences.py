"""Fences — which fenced blocks are structure, and how each kind's info string reads (SPEC §2.4).

A fenced block is **structure** only when its info string is ``embed(…)``, ``template(…)``,
``include(…)`` or the id of a *registered block*; every other fence — a bare one, ``python``, a
dotted id nobody registered — is a **prose code block** that belongs to the text around it. Only
an *exact* leading identifier is reserved: ``embedded-note`` is neither an embed nor an error.

A document that declares ``version: 1.0`` keeps the 1.0 rule instead (any block-id-shaped info is
a block, a bare fence is an error, ``include`` is not reserved); :func:`classify` takes that as
``legacy``.
"""

import re
from collections.abc import Container
from enum import StrEnum

from ..exceptions import MdtyParseError, MdtyTypeError
from .annotations import parse_arg_list
from .embeds import check_embed_spec
from .lexer import fence_head, strip_body_comments_numbered
from .types import EmbedSpec

#: Block-type ids (fence info strings): lowercase segments, optionally dotted.
BLOCK_TYPE_RE = re.compile(r"^[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)*$")

#: The ids the grammar itself owns (SPEC §2.4); a block or a syntax may not claim them.
EMBED_ID = "embed"
TEMPLATE_ID = "template"
INCLUDE_ID = "include"

#: Separates the alternatives of ``only=A|B`` in an include fence.
INCLUDE_ONLY_SEPARATOR = "|"

# The arguments after the reference of an include fence: ``only=…`` and ``as=…``.
_INCLUDE_ARGS_SPLIT_RE = re.compile(r",\s*(?=(?:only|as)\s*=)")
_INCLUDE_RE = re.compile(r"^include\s*\((.*)\)$", re.DOTALL)


class FenceKind(StrEnum):
    """What a fence is."""

    TEMPLATE = "template"
    EMBED = "embed"
    INCLUDE = "include"
    BLOCK = "block"
    CODE = "code"
    """A prose code block (1.1 rule): not structure, kept with the surrounding text."""


def classify(info: str, *, blocks: Container[str], legacy: bool) -> FenceKind:
    """The kind of a backtick fence with info string *info*.

    Under the 1.1 rule an info that is not ``embed``/``template``/``include`` is a block only
    when it is in *blocks* (the registered ids), and a code block otherwise. Under the ``legacy``
    (1.0) rule every non-reserved info is a block — the caller then rejects an invalid one.
    """
    head = fence_head(info)
    if head == TEMPLATE_ID:
        return FenceKind.TEMPLATE
    if head == EMBED_ID:
        return FenceKind.EMBED
    if head == INCLUDE_ID and not legacy:
        return FenceKind.INCLUDE
    if legacy:
        return FenceKind.BLOCK
    return FenceKind.BLOCK if info.strip() in blocks else FenceKind.CODE


def looks_like_a_block_id(info: str) -> bool:
    """Whether an unregistered info reads like a dotted block id (``pricing.table``) — worth an info finding."""
    text = info.strip()
    return "." in text and BLOCK_TYPE_RE.match(text) is not None


def parse_embed_info(info: str) -> EmbedSpec | None:
    """Parse a fence info string that requests an embed — ``embed(mermaid)``.

    Returns ``None`` when *info* is not an embed request (it is then a block
    type id).  Raises :class:`MdtyParseError` on malformed embed arguments.
    """
    text = info.strip()
    if fence_head(text) != EMBED_ID:
        return None
    rest = text[len(EMBED_ID) :].strip()
    if not rest.startswith("(") or not rest.endswith(")"):
        raise MdtyParseError(f"embed fence needs 'embed(<syntax>[, …])', got {info!r}")
    pairs = parse_arg_list(rest[1:-1], context="embed(...)")
    positional = [key for key, value in pairs if value is None]
    named = {key: value for key, value in pairs if value is not None}
    if len(positional) != 1:
        raise MdtyParseError(f"embed fence needs exactly one syntax id, got {info!r}")
    encoding = named.pop("encoding", None) or "text"
    compression = named.pop("compression", None) or "none"
    if named:
        raise MdtyParseError(f"unknown embed argument(s): {', '.join(sorted(named))}")
    try:
        check_embed_spec(positional[0], encoding, compression, where="embed(...)")
    except MdtyTypeError as exc:
        raise MdtyParseError(str(exc), line=exc.line, column=exc.column) from exc
    return EmbedSpec(positional[0], encoding, compression)


def parse_include_info(info: str) -> tuple[str, tuple[str, ...], str | None]:
    """Parse ``include(<ref>[, only=A|B][, as=Name])`` into ``(ref, only, as_name)``.

    The reference is everything before the first ``, only=`` / ``, as=`` — it may itself contain
    commas (``bundle:example-base@>=1,<2/units/header``). Raises :class:`MdtyParseError` on a missing
    reference, an unknown or repeated argument, or an empty ``only`` alternative.
    """
    match = _INCLUDE_RE.match(info.strip())
    if match is None:
        raise MdtyParseError(f"include fence needs 'include(<ref>[, only=A|B][, as=Name])', got {info!r}")
    pieces = _INCLUDE_ARGS_SPLIT_RE.split(match.group(1))
    ref = pieces[0].strip()
    if not ref:
        raise MdtyParseError(f"include fence needs a reference, got {info!r}")
    named: dict[str, str] = {}
    for piece in pieces[1:]:
        key, _, value = piece.partition("=")
        key = key.strip()
        if key in named:
            raise MdtyParseError(f"include argument {key!r} given twice in {info!r}")
        named[key] = value.strip()
    only = (
        tuple(part.strip() for part in named["only"].split(INCLUDE_ONLY_SEPARATOR)) if "only" in named else ()
    )
    if any(not part for part in only):
        raise MdtyParseError(f"include only= has an empty alternative in {info!r}")
    as_name = named.get("as") or None
    if "as" in named and as_name is None:
        raise MdtyParseError(f"include as= is empty in {info!r}")
    return ref, only, as_name


def parse_block_properties(
    body_lines: list[str], block_type: str, *, first_line: int | None = None
) -> dict[str, str]:
    """Parse a block body — one ``key: value`` property per non-blank line.

    The property list is the *only* block DSL the protocol defines (§10), so
    it stays as simple to write as metadata and as easy to validate as
    annotations.  Comment lines are ignored (§7).  Raises
    :class:`MdtyParseError` on malformed or duplicate lines; which keys are
    allowed is a plugin concern (:class:`BlockType`).  *first_line* is the
    1-based source line of ``body_lines[0]``: when given, an error carries
    the line of the property that caused it.
    """
    return parse_block_body(body_lines, block_type, first_line=first_line)[0]


def parse_block_body(
    body_lines: list[str], block_type: str, *, first_line: int | None = None
) -> tuple[dict[str, str], dict[str, int]]:
    """:func:`parse_block_properties`, plus the source line of each property key.

    The second dict is empty unless *first_line* is given.
    """
    properties: dict[str, str] = {}
    lines: dict[str, int] = {}
    for number, raw in strip_body_comments_numbered(body_lines, first_line):
        at = number if first_line is not None else None
        text = raw.strip()
        key, sep, value = text.partition(":")
        key = key.strip()
        if not sep or not key:
            raise MdtyParseError(f"block {block_type!r}: expected 'key: value', got {text!r}", line=at)
        if key in properties:
            raise MdtyParseError(f"block {block_type!r}: duplicate property {key!r}", line=at)
        properties[key] = value.strip()
        if at is not None:
            lines[key] = at
    return properties, lines


__all__ = [
    "BLOCK_TYPE_RE",
    "EMBED_ID",
    "INCLUDE_ID",
    "INCLUDE_ONLY_SEPARATOR",
    "TEMPLATE_ID",
    "FenceKind",
    "classify",
    "looks_like_a_block_id",
    "parse_block_body",
    "parse_block_properties",
    "parse_embed_info",
    "parse_include_info",
]
