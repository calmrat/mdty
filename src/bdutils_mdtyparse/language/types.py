"""TMD type system — scalars, modifiers, and the parsed :class:`TypeSpec`.

The grammar lives in ``SPEC.md`` §3 / §8.  Modifiers
compose **left-to-right**: ``int? [0..150] "age in years"``.

A type expression may also carry **annotations** (``§10``) — taxonomy
concepts attached to the column as presentation metadata, e.g.
``bool @ui.check`` or ``enum(x86|arm) @css.color(value=x86, color=#d9480f)``.
Annotations do not change the column's type or values.

A column of type ``embed(<syntax>, encoding=…, compression=…)`` holds
**embedded content** (§10.5): one typed payload per cell, decoded exactly like
its fenced counterpart (:mod:`bdutils_mdtyparse.embeds`).
"""

import re
from dataclasses import dataclass, replace
from enum import StrEnum

from ..exceptions import MdtyTypeError
from .annotations import Annotation, find_matching_paren, parse_annotation, parse_arg_list
from .embeds import check_embed_spec
from .lexer import nesting_depth
from .limits import TRUSTED_LIMITS, Limit, ParseLimits


class ScalarType(StrEnum):
    """The 11 scalar types defined by TMD v1.0 (§3.1)."""

    STR = "str"
    INT = "int"
    FLOAT = "float"
    BOOL = "bool"
    DATE = "date"
    DATETIME = "datetime"
    TIME = "time"
    UUID = "uuid"
    URL = "url"
    EMAIL = "email"
    JSON = "json"


_SCALARS: dict[str, ScalarType] = {s.value: s for s in ScalarType}


@dataclass(frozen=True, slots=True)
class EmbedSpec:
    """The parameters of an ``embed(...)`` type: which syntax, how encoded."""

    syntax: str
    encoding: str = "text"
    compression: str = "none"

    def to_jsonable(self) -> dict[str, str]:
        return {"syntax": self.syntax, "encoding": self.encoding, "compression": self.compression}


@dataclass(frozen=True)
class TypeSpec:
    """A parsed column type: a scalar plus left-to-right modifiers.

    When the column uses the *inline object* form (``{city: str, zip: str}``),
    ``inline`` holds the field map and ``scalar`` is ``None``.  When it is an
    *embedded content* column (``embed(svg)``), ``embed`` is set instead.
    """

    scalar: ScalarType | None = None
    optional: bool = False
    array: bool = False
    enum: tuple[str, ...] | None = None
    default: str | None = None
    range: tuple[float, float] | None = None
    regex: str | None = None
    description: str | None = None
    fk: tuple[str, str] | None = None
    inline: dict[str, TypeSpec] | None = None
    annotations: tuple[Annotation, ...] = ()
    embed: EmbedSpec | None = None


# ---------------------------------------------------------------------------
# Type-spec parser
# ---------------------------------------------------------------------------

_RANGE_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*\.\.\s*(-?\d+(?:\.\d+)?)\s*$")
_FK_RE = re.compile(r"^->\s*([A-Za-z_]\w*)\s*\.\s*([A-Za-z_]\w*)\s*")

# Tokens that start a new modifier (used to detect the end of a ``= v``
# default value).  ``?`` and ``@`` only count when preceded by whitespace so
# that ``= what?`` keeps the question mark in the default and ``= a@b.com``
# keeps the email address intact.
_MOD_STARTS = re.compile(r"(?:\[\]|enum\(|\[|\"|\-\>|(?<!\S)@|(?<!\S)\?)")

# Embedded content: ``embed(syntax, …)``.
_EMBED_RE = re.compile(r"^embed\s*\(")


def _next_modifier_pos(text: str, start: int) -> int:
    """Find the earliest position >= *start* where a modifier begins."""
    m = _MOD_STARTS.search(text, start)
    return m.start() if m is not None else len(text)


def parse_type_spec(raw: str, *, limits: ParseLimits = TRUSTED_LIMITS) -> TypeSpec:
    """Parse a TMD type expression (§3) into a :class:`TypeSpec`.

    Raises :class:`MdtyTypeError` on unknown scalars or malformed syntax, and
    :class:`~bdutils_mdtyparse.exceptions.LimitError` when inline objects nest deeper than
    ``limits.nesting_depth`` (checked before the recursion starts) or declare more fields than
    ``limits.columns``.
    """
    limits.check(Limit.NESTING_DEPTH, nesting_depth(raw))
    return _parse_type(raw, limits)


def _parse_type(raw: str, limits: ParseLimits) -> TypeSpec:
    # NOTE: annotation modifiers (``@ui.check``) are parsed in
    # :func:`_parse_modifiers`; they compose anywhere a modifier may appear.
    text = raw.strip()
    if not text:
        raise MdtyTypeError("empty type expression")

    # Embedded content: embed(<syntax>[, encoding=…][, compression=…])
    if _EMBED_RE.match(text):
        return _parse_embed(text)

    # Inline object form: {field: type, field: type, ...} — may itself be
    # followed by modifiers/annotations ({city: str} @ui.check).
    if text.startswith("{"):
        end = _find_matching_brace(text, 0)
        if end < 0:
            raise MdtyTypeError(f"unterminated inline object in {raw!r}")
        inner = text[1:end].strip()
        if not inner:
            return _parse_modifiers(TypeSpec(inline={}), text[end + 1 :])
        fields: dict[str, TypeSpec] = {}
        for part in _smart_split(inner, ","):
            part = part.strip()
            if ":" not in part:
                raise MdtyTypeError(f"inline field {part!r} missing ':'")
            name, _, type_raw = part.partition(":")
            name = name.strip()
            if name in fields:
                raise MdtyTypeError(f"duplicate inline field {name!r} in {raw!r}")
            limits.check(Limit.COLUMNS, len(fields) + 1)
            fields[name] = _parse_type(type_raw, limits)
        return _parse_modifiers(TypeSpec(inline=fields), text[end + 1 :])

    # Scalar token
    m = re.match(r"^([a-z]+)", text)
    if not m or m.group(1) not in _SCALARS:
        # Standalone enum(...) — scalar defaults to str
        if text.startswith("enum("):
            return _parse_modifiers(TypeSpec(scalar=ScalarType.STR), text)
        raise MdtyTypeError(f"unknown type {text!r}")
    scalar = _SCALARS[m.group(1)]
    return _parse_modifiers(TypeSpec(scalar=scalar), text[m.end() :])


# Modifier order: ?  []  enum(...)  = v  [range|regex]  "text"  -> T.c


def _parse_embed(text: str) -> TypeSpec:
    """Parse ``embed(<syntax>[, encoding=…][, compression=…])`` plus modifiers."""
    match = _EMBED_RE.match(text)
    assert match is not None  # guarded by the caller
    end = find_matching_paren(text, match.end() - 1)
    if end < 0:
        raise MdtyTypeError(f"unterminated embed(...) in {text!r}")
    pairs = parse_arg_list(text[match.end() : end], context="embed(...)")
    positional = [key for key, value in pairs if value is None]
    named = {key: value for key, value in pairs if value is not None}
    if not positional:
        raise MdtyTypeError("embed(...) requires a syntax id, e.g. embed(svg)")
    if len(positional) > 1:
        raise MdtyTypeError(f"embed(...) takes one syntax id, got {len(positional)}")
    encoding = named.pop("encoding", None) or "text"
    compression = named.pop("compression", None) or "none"
    if named:
        raise MdtyTypeError(f"unknown embed argument(s): {', '.join(sorted(named))}")
    check_embed_spec(positional[0], encoding, compression, where="embed(...)")
    spec = _parse_modifiers(TypeSpec(embed=EmbedSpec(positional[0], encoding, compression)), text[end + 1 :])
    if spec.array:
        raise MdtyTypeError("embed(...) does not compose with [] — embed one payload per cell")
    return spec


def _parse_modifiers(spec: TypeSpec, rest: str) -> TypeSpec:
    """Consume modifiers left-to-right from *rest*.

    Each modifier may appear at most once (§3.2): ``int??`` or ``str[][]`` is
    an authoring mistake, and reporting it is the only way to keep the
    type expression a description rather than a pile of flags.
    """
    seen: set[str] = set()

    def _once(kind: str) -> None:
        if kind in seen:
            raise MdtyTypeError(f"duplicate {kind} modifier in type expression {rest.strip()!r}")
        seen.add(kind)

    i = 0
    n = len(rest)
    while i < n:
        c = rest[i]
        if c.isspace():
            i += 1
            continue

        if c == "?":
            _once("'?'")
            spec = replace(spec, optional=True)
            i += 1

        elif rest[i:].startswith("[]"):
            _once("'[]'")
            spec = replace(spec, array=True)
            i += 2

        elif rest[i:].startswith("enum("):
            _once("enum(...)")
            j = rest.find(")", i)
            if j < 0:
                raise MdtyTypeError("unterminated enum(...)")
            vals = tuple(v.strip() for v in rest[i + 5 : j].split("|"))
            if any(not v for v in vals):
                raise MdtyTypeError("empty alternative in enum()")
            spec = replace(spec, enum=vals)
            i = j + 1

        elif c == "=":
            _once("'=' default")
            j = _next_modifier_pos(rest, i + 1)
            default = rest[i + 1 : j].strip()
            if not default:
                raise MdtyTypeError("empty default value after '='")
            spec = replace(spec, default=default)
            i = j

        elif c == "[":
            _once("a '[...]' constraint")
            j = _find_matching_bracket(rest, i)
            if j < 0:
                raise MdtyTypeError("unterminated '[' in type constraint")
            inner = rest[i + 1 : j].strip()
            rm = _RANGE_RE.fullmatch(inner)
            if rm:
                lo, hi = float(rm.group(1)), float(rm.group(2))
                spec = replace(spec, range=(lo, hi))
            else:
                if not inner:
                    raise MdtyTypeError("empty regex in [...]")
                spec = replace(spec, regex=inner)
            i = j + 1

        elif c == '"':
            _once("a description string")
            j = rest.find('"', i + 1)
            if j < 0:
                raise MdtyTypeError("unterminated description string")
            spec = replace(spec, description=rest[i + 1 : j])
            i = j + 1

        elif rest[i:].startswith("->"):
            _once("a '-> Table.column' relationship")
            fm = _FK_RE.match(rest[i:])
            if not fm:
                raise MdtyTypeError("malformed foreign-key '-> Table.column'")
            spec = replace(spec, fk=(fm.group(1), fm.group(2)))
            i += fm.end()

        elif c == "@":
            annotation, consumed = parse_annotation(rest[i:])
            spec = replace(spec, annotations=(*spec.annotations, annotation))
            i += consumed

        else:
            raise MdtyTypeError(f"unexpected character {c!r} in type expression")

    return spec


def _find_matching_bracket(text: str, start: int) -> int:
    """Find the index of the ``]`` matching the ``[`` at *start*.

    Handles nested brackets (e.g. a regex like ``[^[a-z]+$]``) and skips
    escaped characters.  Returns ``-1`` if no match is found.
    """
    depth = 0
    i = start
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            i += 2
            continue
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _find_matching_brace(text: str, start: int) -> int:
    """Index of the ``}`` matching the ``{`` at *start*.

    Handles nested inline objects (``{a: {b: str}}``) and skips quoted
    text.  Returns ``-1`` if no match is found.
    """
    depth = 0
    in_quotes = False
    i = start
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            i += 2
            continue
        if ch == '"':
            in_quotes = not in_quotes
        elif not in_quotes:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return -1


def _smart_split(text: str, sep: str) -> list[str]:
    """Split *text* on *sep*, respecting nested braces and quotes."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    in_str = False
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            buf.append(c)
            buf.append(text[i + 1])
            i += 2
            continue
        if c == '"' and depth == 0:
            in_str = not in_str
        if not in_str:
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            elif c == sep and depth == 0:
                parts.append("".join(buf))
                buf = []
                i += 1
                continue
        buf.append(c)
        i += 1
    parts.append("".join(buf))
    return parts


# Re-export for callers
__all__ = ["EmbedSpec", "ScalarType", "TypeSpec", "parse_type_spec"]
