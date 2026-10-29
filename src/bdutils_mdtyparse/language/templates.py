"""Templates — named definition sets that datasets and templates extend (§10.6).

A template is declared with a fenced ``template(...)`` block::

    ```template(milestone, merge=override)
    # comments are ignored, like everywhere else
    year: int [2010..2024] "Year"
    arch: enum(x86\\|arm) @css.color(value=x86, color=#d9480f)
    source: str? -> Sources.id
    @ui.table(group=year, rollup=union)
    ```

The body is the same grammar as a table header — one ``name: type`` per line —
plus dataset-level ``@annotations`` and comments: nothing new to learn.
``extends=<template>`` inherits another template's *shape* (its columns carry
over; a bare ``name`` line re-states one):

    ```template(reading, extends=milestone, merge=merge)
    value: float [0..1]      # redeclared — the merge strategy decides
    unit: enum(c|f) = c      # added
    ```

A dataset extends a template with a metadata line, and may then write **bare
column names** — the template already says what they are::

    > template: reading

    | year | unit | value | notes: str? |

Merging is by name, and the template's **merge strategy** decides what a
redeclaration means:

``override`` (default)
    the declaration replaces the inherited definition.
``merge``
    field-level: the declaration wins where it specifies something, the
    template fills every gap (range, description, default, …).
``keep``
    the inherited definition wins; the declaration is dropped with a warning.
``error``
    a redeclaration is reported as an error (the declaration still wins, so
    resolution stays deterministic).

Annotations concatenate — extension first, then inherited, exact duplicates
removed — because they are additive by nature.  Foreign keys ride along like
any other modifier, so a template's *relationships* are inherited with its
types.

Templates are document-scoped and must be **declared before use**, in document
order; that keeps parsing single-pass and every error local to its line.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ..exceptions import MdtyParseError, MdtyTypeError
from .annotations import Annotation, parse_annotation, parse_arg_list
from .lexer import fence_head, strip_body_comments_numbered, unescape
from .limits import TRUSTED_LIMITS, ParseLimits
from .models import Column, MergeNote, Template
from .types import TypeSpec, parse_type_spec

#: What a redeclared column means — see the module docstring.
MERGE_STRATEGIES: tuple[str, ...] = ("override", "merge", "keep", "error")

_TEMPLATE_NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")


@dataclass(frozen=True, slots=True)
class TemplateDirective:
    """The parsed info string of a ``template(...)`` fence."""

    name: str
    extends: str | None = None
    merge: str = "override"


def parse_template_info(info: str) -> TemplateDirective | None:
    """Parse a fence info string that declares a template.

    Returns ``None`` when *info* is not a template declaration (it is then a
    block type id or an embed request).  Raises :class:`MdtyParseError` on
    malformed template arguments.
    """
    text = info.strip()
    if fence_head(text) != "template":  # only the exact id is reserved: `templates-gallery` is not ours
        return None
    rest = text[len("template") :].strip()
    if not rest.startswith("(") or not rest.endswith(")"):
        raise MdtyParseError("template fence needs 'template(<name>[, extends=…][, merge=…])'")
    pairs = parse_arg_list(rest[1:-1], context="template(...)")
    positional = [key for key, value in pairs if value is None]
    named = {key: value for key, value in pairs if value is not None}
    if len(positional) != 1:
        raise MdtyParseError(f"template fence needs exactly one name, got {info!r}")
    name = positional[0]
    if not _TEMPLATE_NAME_RE.match(name):
        raise MdtyParseError(f"invalid template name {name!r} (lowercase letters, digits, dashes)")
    extends = named.pop("extends", None)
    merge = named.pop("merge", None) or "override"
    if named:
        raise MdtyParseError(f"unknown template argument(s): {', '.join(sorted(named))}")
    if merge not in MERGE_STRATEGIES:
        raise MdtyParseError(f"unknown merge strategy {merge!r} (expected one of {MERGE_STRATEGIES})")
    return TemplateDirective(name=name, extends=extends, merge=merge)


def build_template(
    directive: TemplateDirective,
    body_lines: list[str],
    templates: dict[str, Template],
    *,
    line: int,
    limits: ParseLimits = TRUSTED_LIMITS,
) -> tuple[Template, list[MergeNote]]:
    """Resolve a template declaration against the templates declared so far.

    Effective columns are the parent's shape followed by this template's own
    additions; a redeclared column merges under this template's strategy.
    Raises :class:`MdtyParseError` for an unknown parent, an unknown inherith
    reference, or a malformed definition line.
    """
    notes: list[MergeNote] = []
    where = f"template {directive.name!r}"
    parent: Template | None = None
    if directive.extends is not None:
        parent = templates.get(directive.extends)
        if parent is None:
            raise MdtyParseError(
                f"{where}: unknown parent template {directive.extends!r} (declare it before use)"
            )
    columns: list[Column] = [replace(c, inherited=True) for c in parent.columns] if parent is not None else []
    index = {c.name: i for i, c in enumerate(columns)}
    annotations: list[Annotation] = []

    # The body starts on the line after the opening fence; every error and merge note below
    # carries the line of the definition it is about.
    for number, text in strip_body_comments_numbered(body_lines, line + 1):
        try:
            if text.startswith("@"):
                annotation, consumed = parse_annotation(text)
                if consumed != len(text):
                    raise MdtyParseError(f"{where}: unexpected text after annotation: {text[consumed:]!r}")
                annotations.append(annotation)
                continue
            name, sep, type_raw = text.partition(":")
            name = name.strip()
            if not name:
                raise MdtyParseError(f"{where}: empty column name")
            if not sep:
                if name not in index:
                    target = f"template {directive.extends!r}" if parent else "a parent template"
                    raise MdtyParseError(f"{where}: column {name!r} is not defined by {target}")
                inherited = columns[index[name]]
                columns[index[name]] = replace(inherited, inherited=True)
                continue  # bare name — the parent's column stands, marked as inherited
            spec = parse_type_spec(unescape(type_raw), limits=limits)
            if name in index:
                column, merge_notes = resolve_column(
                    columns[index[name]], spec, directive.merge, where=where, line=number
                )
                columns[index[name]] = column
                notes.extend(merge_notes)
            else:
                index[name] = len(columns)
                columns.append(Column(name=name, type_spec=spec, origin=directive.name))
        except (MdtyParseError, MdtyTypeError) as exc:
            exc.locate(number)
            raise

    inherited_annotations = parent.annotations if parent is not None else ()
    template = Template(
        name=directive.name,
        columns=columns,
        annotations=merge_annotations(annotations, inherited_annotations),
        extends=directive.extends,
        merge=directive.merge,
        line=line,
    )
    return template, notes


def resolve_column(
    parent: Column,
    declared: TypeSpec | None,
    strategy: str,
    *,
    where: str,
    line: int | None = None,
) -> tuple[Column, list[MergeNote]]:
    """Resolve one column against the template's definition of the same name.

    ``declared=None`` means a bare name: the template's definition is
    inherited whole.  Otherwise the template's merge strategy decides;
    *line* (when known) is the source line of the declaration, recorded on
    any :class:`MergeNote` it produces.
    """
    if declared is None:
        return Column(name=parent.name, type_spec=parent.type_spec, origin=parent.origin, inherited=True), []
    if strategy == "keep":
        return (
            Column(name=parent.name, type_spec=parent.type_spec, origin=parent.origin),
            [
                MergeNote(
                    "warning",
                    f"{where}: column {parent.name!r} keeps the definition inherited from "
                    f"template {parent.origin!r} (merge=keep); the declaration here is ignored",
                    line=line,
                )
            ],
        )
    notes: list[MergeNote] = []
    if strategy == "error":
        notes.append(
            MergeNote(
                "error",
                f"{where}: column {parent.name!r} is redeclared, but template "
                f"{parent.origin!r} sets merge=error",
                line=line,
            )
        )
    spec = _merge_specs(parent.type_spec, declared, strategy)
    spec = replace(spec, annotations=merge_annotations(declared.annotations, parent.type_spec.annotations))
    origin = parent.origin if strategy == "merge" else None
    return Column(name=parent.name, type_spec=spec, origin=origin), notes


def merge_annotations(
    primary: Sequence[Annotation],
    inherited: Sequence[Annotation],
) -> tuple[Annotation, ...]:
    """Concatenate annotations, primary first, dropping exact duplicates."""
    merged: list[Annotation] = list(primary)
    for annotation in inherited:
        if not any(a.concept == annotation.concept and a.args == annotation.args for a in merged):
            merged.append(annotation)
    return tuple(merged)


def _merge_specs(inherited: TypeSpec, declared: TypeSpec, strategy: str) -> TypeSpec:
    """The type expression after merging — whole-field, or field-by-field."""
    if strategy == "keep":
        return inherited
    if strategy != "merge":
        return declared
    return TypeSpec(
        scalar=declared.scalar or inherited.scalar,
        optional=declared.optional or inherited.optional,
        array=declared.array or inherited.array,
        enum=declared.enum or inherited.enum,
        default=declared.default if declared.default is not None else inherited.default,
        range=declared.range or inherited.range,
        regex=declared.regex or inherited.regex,
        description=declared.description or inherited.description,
        fk=declared.fk or inherited.fk,
        inline=declared.inline if declared.inline is not None else inherited.inline,
        embed=declared.embed or inherited.embed,
    )


__all__ = [
    "MERGE_STRATEGIES",
    "TemplateDirective",
    "build_template",
    "merge_annotations",
    "parse_template_info",
    "resolve_column",
]
