"""The annotation primitive — ``@domain.name(k=v, …)`` presentation tags.

Annotations attach a taxonomy concept (:mod:`bdutils_mdtyparse.vocabulary`) to a
**dataset** (a metadata line, §5) or a **column** (part of the type
expression, §3).  They are presentation metadata only: they never change a
cell's value or its type.

Grammar::

    annotation  := '@' id ( '(' args? ')' )?
    id          := segment ( '.' segment )+        # 'ui.check', 'css.color'
    args        := arg ( ',' arg )*
    arg         := key ( '=' value )?              # a bare key is a flag
    value       := bare-token | '"' quoted '"'

Bare tokens may not contain whitespace, ``,``, ``(`` or ``)`` — quote the
value for anything else (``label="Arm \u2014 2024"``).  Unknown concepts and
unknown arguments are *forward-compatible*: the parser keeps them, validation
warns, renderers ignore them.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from ..exceptions import MdtyTypeError

_CONCEPT_RE = re.compile(r"@([a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)+)")
_ARG_KEY_RE = re.compile(r"^[a-z][a-z0-9_-]*$")


@dataclass(frozen=True)
class Annotation:
    """One ``@concept(args)`` tag, attached to a dataset or a column."""

    concept: str
    args: dict[str, str] = field(default_factory=dict)

    def arg(self, name: str, default: str | None = None) -> str | None:
        """Return argument *name* (``""`` for a bare flag), or *default*."""
        return self.args.get(name, default)

    def has(self, name: str) -> bool:
        """Whether argument *name* is present (even as a bare flag)."""
        return name in self.args

    def to_jsonable(self) -> dict[str, object]:
        return {"concept": self.concept, "args": dict(self.args)}

    def __str__(self) -> str:  # round-trip-ish, for messages/debugging
        if not self.args:
            return f"@{self.concept}"
        inner = ", ".join(f"{k}={v!r}" for k, v in self.args.items())
        return f"@{self.concept}({inner})"


def parse_annotation(text: str) -> tuple[Annotation, int]:
    """Parse an annotation from the start of *text*.

    Returns ``(annotation, consumed_characters)`` so a caller walking a type
    expression can continue where the annotation ended.  Raises
    :class:`MdtyTypeError` on malformed syntax.
    """
    match = _CONCEPT_RE.match(text)
    if match is None:
        raise MdtyTypeError(f"malformed annotation {text!r}: expected '@domain.name'")
    concept = match.group(1)
    i = match.end()
    args: dict[str, str] = {}

    if i < len(text) and text[i] == "(":
        end = find_matching_paren(text, i)
        if end < 0:
            raise MdtyTypeError(f"unterminated annotation arguments in {text!r}")
        for key, value in parse_arg_list(text[i + 1 : end], context=f"@{concept}"):
            args[key] = value or ""
        i = end + 1

    return Annotation(concept=concept, args=args), i


def parse_arg_list(text: str, *, context: str) -> list[tuple[str, str | None]]:
    """Parse ``key=value, key2, …`` texts into ordered pairs.

    *text* is the argument list *without* the surrounding parentheses.  A key
    written without ``=`` yields ``None`` — that is how *positional* arguments
    (``embed(mermaid, encoding=base64)``) are told from named ones.  Parentheses
    inside quoted values are fine; ``""`` quoting protects spaces and commas.

    Raises :class:`MdtyTypeError` (naming *context*) on malformed or duplicate
    arguments.
    """
    pairs: list[tuple[str, str | None]] = []
    for raw in _split_args(text):
        key, value = _parse_arg(raw, context)
        if any(existing == key for existing, _ in pairs):
            raise MdtyTypeError(f"duplicate argument {key!r} in {context}")
        pairs.append((key, value))
    return pairs


def annotations_named(annotations: Iterable[Annotation], concept: str) -> list[Annotation]:
    """Every annotation in *annotations* with exactly this concept id."""
    return [a for a in annotations if a.concept == concept]


def first_annotation(annotations: Iterable[Annotation], concept: str) -> Annotation | None:
    """The first annotation with this concept id, or ``None``."""
    return next((a for a in annotations if a.concept == concept), None)


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def find_matching_paren(text: str, start: int) -> int:
    """Index of the ``)`` matching ``text[start]`` — quote-aware, no nesting."""
    i = start + 1
    in_quotes = False
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            i += 2
            continue
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == ")" and not in_quotes:
            return i
        i += 1
    return -1


def _split_args(text: str) -> list[str]:
    """Split argument text on top-level commas (quotes protect commas)."""
    if not text.strip():
        return []
    parts: list[str] = []
    buf: list[str] = []
    in_quotes = False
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
        if ch == "," and not in_quotes:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return parts


def _parse_arg(raw: str, context: str) -> tuple[str, str | None]:
    """Parse one ``key`` or ``key=value`` argument (``None`` = bare key)."""
    text = raw.strip()
    if not text:
        raise MdtyTypeError(f"empty argument in {context}")
    key, sep, value = text.partition("=")
    key = key.strip()
    if not _ARG_KEY_RE.match(key):
        raise MdtyTypeError(f"invalid argument name {key!r} in {context}")
    if not sep:
        return key, None
    value = value.strip()
    if value.startswith('"'):
        if len(value) < 2 or not value.endswith('"'):
            raise MdtyTypeError(f"unterminated quoted value for {key!r} in {context}")
        return key, _unquote(value)
    if not value:
        raise MdtyTypeError(f"empty value for {key!r} in {context}")
    if any(c.isspace() or c in ",()" for c in value):
        raise MdtyTypeError(f"bare value {value!r} for {key!r} in {context} needs quoting")
    return key, value


def _unquote(value: str) -> str:
    """Strip the surrounding quotes and unescape ``\\"`` / ``\\\\``."""
    out: list[str] = []
    i = 1
    while i < len(value) - 1:
        ch = value[i]
        if ch == "\\" and i + 1 < len(value) - 1 and value[i + 1] in ('"', "\\"):
            out.append(value[i + 1])
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


__all__ = [
    "Annotation",
    "annotations_named",
    "find_matching_paren",
    "first_annotation",
    "parse_annotation",
    "parse_arg_list",
]
