"""Cell value parsing — raw cell text → typed Python value or sentinel.

Sentinel semantics (§4.5): ``null`` → ``None``, empty → ``MISSING``,
``UNKNOWN`` → ``UNKNOWN``, ``N/A`` → ``NA``, ``nan`` → ``float("nan")``.
Defaults apply only to ``MISSING``, never to ``null``.
"""

import datetime as _dt
import json
import math
import re
import uuid as _uuid
from typing import TypeGuard
from urllib.parse import urlparse

from email_validator import validate_email

from ..exceptions import MdtyTypeError
from .embeds import Embed
from .lexer import nesting_depth
from .limits import TRUSTED_LIMITS, Limit, ParseLimits
from .sentinels import MISSING, NA, UNKNOWN
from .types import ScalarType, TypeSpec

_NULL = "null"
_NAN = "nan"
_UNKNOWN = "UNKNOWN"
_NA = "N/A"

_BOOL_TRUE = {"true", "True", "1", "yes"}
_BOOL_FALSE = {"false", "False", "0", "no"}


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def parse_cell(raw: str, spec: TypeSpec, *, limits: ParseLimits = TRUSTED_LIMITS) -> object:
    """Parse one raw cell into a typed value (or sentinel).

    Raises :class:`MdtyTypeError` for malformed literals and
    :class:`~bdutils_mdtyparse.exceptions.LimitError` for a JSON value nested deeper than
    ``limits.nesting_depth``.  Constraint checks (optionality, enum, range, regex) are left to
    :mod:`validate`.
    """
    raw = raw.strip()
    # Backtick-wrapped cell: the text between the backticks is the **literal**
    # value for string columns (§4.3) — the general "this is text, not a
    # literal" form — while typed columns still parse their content
    # (``\`2013\``` is still a year).
    quoted = len(raw) >= 2 and raw.startswith("`") and raw.endswith("`")
    if quoted:
        raw = raw[1:-1]
        if (
            spec.inline is None
            and spec.embed is None
            and not spec.array
            and spec.scalar in (None, ScalarType.STR)
        ):
            return raw
    if raw == "":
        if spec.default is not None:
            return _parse_literal(spec.default, spec, limits)
        return MISSING
    if raw == _NULL:
        return None
    if raw == _UNKNOWN:
        return UNKNOWN
    if raw == _NA:
        return NA
    if spec.embed is not None:
        # Embedded content column (``embed(svg)``): the cell *is* the payload.
        return Embed(
            syntax=spec.embed.syntax,
            content=raw,
            encoding=spec.embed.encoding,
            compression=spec.embed.compression,
            source="inline",
        )
    if spec.array:
        return [_parse_element(el, spec, limits) for el in _split_array(raw)]
    if spec.inline is not None:
        return _parse_inline_value(raw, spec.inline, limits)
    return _parse_literal(raw, spec, limits)


# ---------------------------------------------------------------------------
# Arrays
# ---------------------------------------------------------------------------


def _split_array(raw: str) -> list[str]:
    """Split an array cell on unescaped commas *outside* brackets and quotes.

    Commas inside ``{…}`` belong to the element (an inline object, or a JSON
    literal) and commas inside ``[…]`` belong to a nested JSON array, so
    ``{lat: 52.5, lon: 13.4}, {lat: 48.1, lon: 11.6}`` is two elements — and
    so is ``[1, 2], [3, 4]``.  Quoted elements may contain commas of their
    own.  (§4.6 fixes these rules; the writer relies on them to write an
    element without adding quotes it cannot remove again.)
    """
    text = raw.strip()
    if text == "[]":
        return []
    parts: list[str] = []
    buf: list[str] = []
    in_quotes = False
    brace = 0
    bracket = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            buf.append(ch)
            buf.append(text[i + 1])
            i += 2
            continue
        if ch == '"':
            in_quotes = not in_quotes
            buf.append(ch)
        elif ch == "{":
            brace += 1
            buf.append(ch)
        elif ch == "}":
            brace = max(0, brace - 1)
            buf.append(ch)
        elif ch == "[":
            bracket += 1
            buf.append(ch)
        elif ch == "]":
            bracket = max(0, bracket - 1)
            buf.append(ch)
        elif ch == "," and not in_quotes and brace == 0 and bracket == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    parts.append("".join(buf).strip())
    return parts


def _parse_element(raw: str, spec: TypeSpec, limits: ParseLimits) -> object:
    """Parse one array element, honouring sentinels and quoted strings."""
    el = raw.strip()
    if el == "":
        return MISSING
    if el == _NULL:
        return None
    if el == _UNKNOWN:
        return UNKNOWN
    if el == _NA:
        return NA
    if spec.inline is not None:
        # An array of objects: `{lat: 52.5, lon: 13.4}, …`.  The element may
        # be quoted because it contains commas (the writer does that).
        return _parse_inline_value(_strip_quotes(el), spec.inline, limits)
    return _parse_literal(el, spec, limits)


# ---------------------------------------------------------------------------
# Inline objects
# ---------------------------------------------------------------------------


def _parse_inline_value(raw: str, inline: dict[str, TypeSpec], limits: ParseLimits) -> dict[str, object]:
    """Parse ``{city: NYC, zip: 10001}`` against an inline field map."""
    text = raw.strip()
    if text.startswith("{") and text.endswith("}"):
        text = text[1:-1]
    result: dict[str, object] = {}
    for part in _split_array(text):
        part = part.strip()
        if not part:
            continue
        if ":" not in part:
            raise MdtyTypeError(f"inline object field {part!r} missing ':'")
        key, _, val = part.partition(":")
        key = key.strip()
        if key not in inline:
            raise MdtyTypeError(f"unknown inline field {key!r}")
        if key in result:
            raise MdtyTypeError(f"inline object field {key!r} given twice (§4.6)")
        result[key] = parse_cell(val.strip(), inline[key], limits=limits)
    return result


# ---------------------------------------------------------------------------
# Scalar literals
# ---------------------------------------------------------------------------


def _parse_literal(raw: str, spec: TypeSpec, limits: ParseLimits) -> object:
    scalar = spec.scalar
    if scalar is None:
        raise MdtyTypeError("no scalar type for literal")
    if raw == _NAN and scalar is ScalarType.FLOAT:
        return float("nan")
    try:
        if scalar is ScalarType.STR:
            return _strip_quotes(raw)
        if scalar is ScalarType.INT:
            return int(raw)
        if scalar is ScalarType.FLOAT:
            return float(raw)
        if scalar is ScalarType.BOOL:
            return _parse_bool(raw)
        if scalar is ScalarType.DATE:
            return _dt.date.fromisoformat(raw)
        if scalar is ScalarType.DATETIME:
            return _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if scalar is ScalarType.TIME:
            return _dt.time.fromisoformat(raw)
        if scalar is ScalarType.UUID:
            return _uuid.UUID(raw)
        if scalar is ScalarType.URL:
            return _parse_url(raw)
        if scalar is ScalarType.EMAIL:
            return _parse_email(raw)
        if scalar is ScalarType.JSON:
            # json.loads recurses: a nesting bomb is refused by a linear scan before it starts.
            limits.check(Limit.NESTING_DEPTH, nesting_depth(raw))
            return json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise MdtyTypeError(f"invalid {scalar.value} literal {raw!r}: {exc}") from exc
    raise MdtyTypeError(f"unhandled scalar {scalar}")


def _strip_quotes(raw: str) -> str:
    """Strip surrounding double quotes (``"quoted"`` → ``quoted``)."""
    if len(raw) >= 2 and raw.startswith('"') and raw.endswith('"'):
        return raw[1:-1]
    return raw


def _parse_bool(raw: str) -> bool:
    if raw in _BOOL_TRUE:
        return True
    if raw in _BOOL_FALSE:
        return False
    raise ValueError(f"expected true/false, got {raw!r}")


def _parse_url(raw: str) -> str:
    parsed = urlparse(raw)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError(f"not an absolute URL: {raw!r}")
    return raw


def _parse_email(raw: str) -> str:
    info = validate_email(raw, check_deliverability=False)
    return info.normalized


# ---------------------------------------------------------------------------
# Helpers for validation
# ---------------------------------------------------------------------------


def is_numeric(value: object) -> TypeGuard[int | float]:
    """Return ``True`` if *value* is an int/float (and not NaN)."""
    return isinstance(value, (int, float)) and not (isinstance(value, float) and math.isnan(value))


#: A quantified group that itself contains a quantifier — ``(a+)+``, the classic
#: catastrophic-backtracking shape.
_NESTED_QUANTIFIER_RE = re.compile(r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)[+*?{]")
#: A back-reference (``\1``, ``(?P=name)``) or a look-around (``(?=``, ``(?!``, ``(?<=``, ``(?<!``): constructs
#: whose cost depends on the subject in ways a length cap does not bound.
_BACKREFERENCE_RE = re.compile(r"\\[1-9]|\(\?P=")
_LOOKAROUND_RE = re.compile(r"\(\?(?:=|!|<=|<!)")


def has_nested_quantifier(pattern: str) -> bool:
    """Whether *pattern* has the ``(a+)+`` shape — a heuristic: it flags shapes, not proven blow-ups."""
    return _NESTED_QUANTIFIER_RE.search(pattern) is not None


def unsafe_regex_reason(pattern: str) -> str | None:
    """Why an untrusted document may not run *pattern* as written, or ``None`` when it may.

    Python's ``re`` cannot be interrupted, so a hostile pattern is *refused*, never timed out:
    nested quantifiers, back-references and look-arounds are screened out (SPEC §15.2).
    """
    if has_nested_quantifier(pattern):
        return "a quantified group contains a quantifier"
    if _BACKREFERENCE_RE.search(pattern):
        return "it uses a back-reference"
    if _LOOKAROUND_RE.search(pattern):
        return "it uses a look-around"
    return None


def matches_regex(value: object, pattern: str) -> bool:
    """Return ``True`` if *value* (str) matches *pattern*.

    An uncompilable *pattern* (a malformed ``[regex]`` constraint in the
    source document) is treated as a non-match rather than propagating
    ``re.error`` — callers such as :func:`bdutils_mdtyparse.validate.validate`
    document that they never raise on data issues.
    """
    if not isinstance(value, str):
        return False
    try:
        return re.fullmatch(pattern, value) is not None
    except re.error:
        return False


__all__ = ["has_nested_quantifier", "is_numeric", "matches_regex", "parse_cell", "unsafe_regex_reason"]
