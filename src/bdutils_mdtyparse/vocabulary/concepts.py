"""Concept taxonomy models — the vocabulary extension metadata is written in.

A *concept* is a named, indexed term in the TMD taxonomy (``ui.check``,
``css.color``, ``html.details`` …).  Concepts are the protocol's shared
vocabulary for things that are **not data**: presentation of a column, a
control on the rendered page, a UX convention a view follows.

Concepts never change data semantics.  They are attached to a dataset or a
column with an :class:`~bdutils_mdtyparse.annotations.Annotation` and
interpreted by plugins (renderers / converters).  Unknown concepts are
forward-compatible: parsers keep them, validation warns, renderers ignore
them.

The taxonomy is **indexed** — every known concept has a stable dotted id and
can be looked up, searched, walked as a tree, and asked which plugin
*provides* it (:mod:`bdutils_mdtyparse.vocabulary.taxonomy`).
"""

import re
from dataclasses import dataclass, field
from enum import StrEnum

#: A concept id: lowercase dotted segments, at least two of them
#: (``<domain>.<name>`` — ``ui.check``, ``core.modifier.foreign-key``).
_CONCEPT_ID_RE = re.compile(r"^[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)+$")


class ConceptStatus(StrEnum):
    """Lifecycle of a concept in the taxonomy."""

    STABLE = "stable"
    EXPERIMENTAL = "experimental"
    DEPRECATED = "deprecated"


class ParamKind(StrEnum):
    """How an annotation argument's value is interpreted by validation."""

    STR = "str"
    INT = "int"
    BOOL = "bool"
    ENUM = "enum"  # one of ``Param.choices``
    COLUMN = "column"  # name of a column in the same dataset
    ANY = "any"


class ColumnRole(StrEnum):
    """The data shape a presentation binding needs — the column it names must read as this.

    A role is the *semantic* expectation a renderer has of a column (a chart plots numbers, a
    ``fragment`` steps a boolean, ``media`` holds an embed, an icon column holds names); a bound
    column that cannot serve it is reported by validation (:data:`Code.BINDING_COLUMN_TYPE`) instead
    of degrading silently at render time.  A ``None`` role means any column serves.
    """

    NUMERIC = "numeric"  # int/float — a plotted value
    BOOL = "bool"  # a check column (timeline lanes, a slides ``fragment``)
    EMBED = "embed"  # an ``embed(<syntax>)`` column
    GLYPH = "glyph"  # str cells naming an icon/emoji (§10.7)


@dataclass(frozen=True, slots=True)
class Param:
    """One argument a concept's annotation accepts.

    ``@ui.marker(value=arm, shape=square)`` — ``value`` requires a value,
    ``shape`` is one of an enum.  Flag annotations may omit every parameter.
    """

    name: str
    kind: ParamKind = ParamKind.ANY
    summary: str = ""
    required: bool = False
    choices: tuple[str, ...] = ()
    default: str | None = None
    role: ColumnRole | None = None
    """The data shape the named column must have (COLUMN kind only); ``None`` accepts any column."""

    def rejection(self, value: str) -> str | None:
        """Return why *value* is not acceptable, or ``None`` if it is."""
        if self.kind is ParamKind.ENUM and value not in self.choices:
            return f"expected one of {self.choices}"
        if self.kind is ParamKind.INT and not _is_int(value):
            return "expected an integer"
        if self.kind is ParamKind.BOOL and value.lower() not in _BOOL_LITERALS:
            return "expected true/false"
        if (self.kind is ParamKind.COLUMN or self.required) and not value:
            return "expected a value"
        return None

    def to_jsonable(self) -> dict[str, object]:
        return {
            "name": self.name,
            "kind": self.kind.value,
            "summary": self.summary,
            "required": self.required,
            "choices": list(self.choices),
            "default": self.default,
            "role": self.role.value if self.role is not None else None,
        }


def _is_int(value: str) -> bool:
    return value.lstrip("-").isdigit()


_BOOL_LITERALS = frozenset({"true", "false", "1", "0", "yes", "no"})


@dataclass(frozen=True, slots=True)
class Concept:
    """An indexed taxonomy entry.

    ``parents`` gives the tree its structure (``core.scalar.int`` →
    ``core.scalar`` → ``core.scalar``'s parent ``core.type`` …); ``see_also``
    links sideways to related concepts.  ``params`` describes the arguments
    the concept's annotation accepts, so validation can check them.
    """

    id: str
    title: str
    summary: str = ""
    status: ConceptStatus = ConceptStatus.STABLE
    since: str = "1.0"
    parents: tuple[str, ...] = ()
    see_also: tuple[str, ...] = ()
    params: tuple[Param, ...] = field(default_factory=tuple)
    role: ColumnRole | None = None
    """The data shape a *column* carrying this concept must have (``@ui.check`` reads a bool)."""

    @property
    def domain(self) -> str:
        """The first dotted segment — ``core``, ``html``, ``css``, ``ui``, ``ux``."""
        return self.id.split(".", 1)[0]

    @property
    def name(self) -> str:
        """The id's last segment (``ui.check`` → ``check``)."""
        return self.id.rsplit(".", 1)[-1]

    def param(self, name: str) -> Param | None:
        """Look up a declared parameter by name."""
        return next((p for p in self.params if p.name == name), None)

    def to_jsonable(self, *, provider: str | None = None) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "summary": self.summary,
            "domain": self.domain,
            "status": self.status.value,
            "since": self.since,
            "parents": list(self.parents),
            "see_also": list(self.see_also),
            "params": [p.to_jsonable() for p in self.params],
            "role": self.role.value if self.role is not None else None,
            "provider": provider,
        }


def check_concept_id(concept_id: str) -> str | None:
    """Return an error message if *concept_id* is not a valid concept id."""
    if not _CONCEPT_ID_RE.match(concept_id):
        return f"invalid concept id {concept_id!r}: expected lowercase dotted segments like 'ui.check'"
    return None


__all__ = [
    "ColumnRole",
    "Concept",
    "ConceptStatus",
    "Param",
    "ParamKind",
    "check_concept_id",
]
