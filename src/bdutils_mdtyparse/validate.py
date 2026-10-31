"""TMD validation — constraints, sentinel rules, count, referential integrity.

Validation never raises on data issues — it returns a list of :class:`Issue`
objects (errors + warnings) for the caller to decide what to do.

Extension metadata (§10) is validated against the plugin indexes: an unknown
concept, an unknown argument, a bad enum value, a missing required argument, a
column reference that names no column, an unknown block type or block property
— all are **warnings** (forward-compatible: a document from a newer protocol
version must still load), while data problems stay errors.
"""

import functools
import json
import re
from collections.abc import Collection, Iterator, Mapping

from .codes import LIMIT_CODE_PREFIX, Code, Severity
from .document_checks import DEFAULT_HOST_SCHEMES, check_document
from .exceptions import LimitError, MdtyError
from .kinds import KIND_KEY, DocumentKind, check_kind, document_kind
from .language.annotations import Annotation
from .language.embeds import Embed
from .language.issue import Issue
from .language.limits import TRUSTED_LIMITS, Limit, ParseLimits
from .language.models import Block, Column, Dataset, Document
from .language.parser import FORMAT_VALUES, SUPPORTED_VERSIONS
from .language.sentinels import MISSING, NA, UNKNOWN
from .language.types import ScalarType, TypeSpec
from .language.values import is_numeric, matches_regex, unsafe_regex_reason
from .language.writer import write_cell
from .plugins import BlockType, Syntax, default_registry
from .vocabulary import ColumnRole, ParamKind, Taxonomy
from .vocabulary.resources import COLOR_TOKENS, SCHEME_VALUES, Resources

#: The most columns a layout block may declare.
_COLUMNS_MAX = 6

type _At = tuple[int | None, int | None]
"""A source position: ``(line, col)``, either part ``None`` when unknown."""

_NOWHERE: _At = (None, None)


def _issue(
    severity: str,
    ds: Dataset | None,
    column: str | None,
    row: int | None,
    message: str,
    at: _At,
    code: Code | str,
) -> Issue:
    """An :class:`Issue` at *at* (``0`` and ``None`` both mean "unknown").

    A finding about a spliced section carries that section's include reference as its ``source``, so the text
    a reader must fix is named whenever it did not come from this file (§2.6).
    """
    line, col = at
    return Issue(
        severity,
        ds.name if ds is not None else None,
        column,
        row,
        message,
        line or None,
        col or None,
        code.value if isinstance(code, Code) else code,
        source=ds.source_ref if ds is not None else None,
    )


def _at_dataset(ds: Dataset) -> _At:
    return (ds.line, None)


def _at_meta(ds: Dataset, key: str | None = None) -> _At:
    """The metadata line for *key* — falling back to where the metadata starts, then the dataset."""
    meta = ds.metadata
    if meta is None:
        return _at_dataset(ds)
    return (meta.key_lines.get(key or "") or meta.line or ds.line, None)


def _at_column(ds: Dataset, name: str | None) -> _At:
    """The header cell of column *name* — or the dataset header when there is none."""
    col = ds.column(name) if name is not None else None
    if col is None or not col.line:
        return _at_dataset(ds)
    return (col.line, col.col)


def _at_cell(ds: Dataset, ri: int, ci: int) -> _At:
    return ds.cell_position(ri, ci) or _at_column(
        ds, ds.columns[ci].name if 0 <= ci < len(ds.columns) else None
    )


# ---------------------------------------------------------------------------
# Public
# ---------------------------------------------------------------------------


def validate(
    document: Document,
    *,
    taxonomy: Taxonomy | None = None,
    blocks: Mapping[str, BlockType] | None = None,
    syntaxes: Mapping[str, Syntax] | None = None,
    resources: Resources | None = None,
    kinds: Mapping[str, DocumentKind] | None = None,
    kind: str | DocumentKind | None = None,
    limits: ParseLimits | None = None,
    link_schemes: Collection[str] = DEFAULT_HOST_SCHEMES,
) -> list[Issue]:
    """Run all validation checks on a parsed :class:`Document`.

    Returns a flat list of :class:`Issue`s.  Empty list = all clear.  Never raises on the
    document's content.  *taxonomy*, *blocks*, *syntaxes* and *resources* default to the built-in
    plugin registry's indexes; callers that compose their own plugins pass their own. *limits*
    (default: the trusted preset) also decides how a document's own regex constraints are treated:
    under an untrusted profile a pattern that could backtrack catastrophically is refused, not run
    (SPEC §15.2). *link_schemes* are the link schemes the host answers (``urn:``, ``blob:`` …); the
    document-layer checks (prose links, ids, includes, reserved datasets) are described in
    :mod:`bdutils_mdtyparse.document_checks`. *kinds* are the declared document kinds (default: every
    registered one) and *kind* is the shape to check against — an id or a declaration, defaulting to the
    ``kind:`` the document declares itself; an id nobody registered is a warning, never an error (§10.14).
    """
    bounds = limits if limits is not None else TRUSTED_LIMITS
    concepts = taxonomy
    block_types = blocks
    syntax_index = syntaxes
    presentation = resources
    kind_index = kinds
    if (
        concepts is None
        or block_types is None
        or syntax_index is None
        or presentation is None
        or (kind_index is None and (kind is not None or document_kind(document) is not None))
    ):
        registry = default_registry()
        concepts = concepts if concepts is not None else registry.taxonomy
        block_types = block_types if block_types is not None else {b.id: b for b in registry.blocks()}
        syntax_index = syntax_index if syntax_index is not None else {s.id: s for s in registry.syntaxes()}
        presentation = presentation if presentation is not None else registry.resources()
        kind_index = kind_index if kind_index is not None else {k.id: k for k in registry.kinds()}
    issues: list[Issue] = []
    ds_index: dict[str, Dataset] = {}
    for note in document.template_notes:
        issues.append(
            Issue(
                note.severity,
                note.dataset,
                None,
                None,
                note.message,
                note.line,
                code=Code.TEMPLATE_MERGE.value,
            )
        )
    _validate_file_start(document, issues)
    for ds in document.datasets:
        if ds.name in ds_index:
            issues.append(
                _issue(
                    "warning",
                    ds,
                    None,
                    None,
                    f"duplicate dataset name {ds.name!r} — names should be unique, foreign keys resolve by name (§2)",
                    _at_dataset(ds),
                    Code.DATASET_DUPLICATE,
                )
            )
        ds_index[ds.name] = ds
        _validate_metadata(ds, presentation, issues)
        _validate_annotations(ds, concepts, issues)
        _validate_blocks(ds, block_types, issues)
        _validate_value_cover(ds, concepts, issues)
        _validate_embeds(ds, syntax_index, issues, bounds)
        _validate_glyphs(ds, presentation, concepts, block_types, issues)
        _validate_colours(ds, issues)
        _validate_layouts(ds, presentation, issues)
        _validate_regexes(ds, bounds, issues)
        for ci, col in enumerate(ds.columns):
            for ri, row in enumerate(ds.rows):
                _validate_value(ds, col, ci, ri, row[ci], issues, syntax_index, bounds)
        _validate_count(ds, issues)
    _validate_fks(document, ds_index, issues)
    _validate_kind(document, requested=kind, kinds=kind_index or {}, issues=issues)
    issues.extend(check_document(document, limits=bounds, link_schemes=link_schemes))
    return issues


def _validate_kind(
    document: Document,
    *,
    requested: str | DocumentKind | None,
    kinds: Mapping[str, DocumentKind],
    issues: list[Issue],
) -> None:
    """§10.14 — the document against the kind it claims (or the one the caller names).

    An unknown kind id is a warning: a document from a newer producer must still load, and its shape is
    then simply unchecked.
    """
    wanted = requested if requested is not None else document_kind(document)
    if wanted is None:
        return
    kind = wanted if isinstance(wanted, DocumentKind) else kinds.get(wanted)
    if kind is None:
        ds = document.datasets[0] if document.datasets else None
        issues.append(
            _issue(
                "warning",
                ds,
                None,
                None,
                f"unknown kind {wanted!r} — its shape is not checked (declared with metadata {KIND_KEY!r})",
                _at_meta(ds, KIND_KEY) if ds is not None else _NOWHERE,
                Code.KIND_UNKNOWN,
            )
        )
        return
    issues.extend(check_kind(document, kind))


# ---------------------------------------------------------------------------
# Metadata checks
# ---------------------------------------------------------------------------


def _validate_file_start(document: Document, issues: list[Issue]) -> None:
    """§5.1 — the *first* metadata blockquote declares format and version.

    A document may legitimately carry no metadata at all (§2 snippets); once
    a metadata blockquote exists, though, a parser should be able to identify
    the format without guessing, so the two enum-constrained keys belong at
    its start.
    """
    for ds in document.datasets:
        meta = ds.metadata
        if meta is None:
            continue
        for key, value in (("format", meta.format), ("version", meta.version)):
            if value is None:
                issues.append(
                    _issue(
                        "warning",
                        ds,
                        None,
                        None,
                        f"metadata blockquote should start with {key!r} (§5.1 deterministic file start)",
                        _at_meta(ds),
                        Code.META_START,
                    )
                )
        return


def _validate_metadata(ds: Dataset, resources: Resources, issues: list[Issue]) -> None:
    meta = ds.metadata
    if meta is None:
        return
    # A `count`/`required` value that did not fit its declared type was kept
    # as written (models.Metadata.from_lines) — say so instead of losing it.
    for key, expected in (
        ("count", "a non-negative integer"),
        ("required", "one of true/false/1/0/yes/no (case-insensitive)"),
    ):
        if key in meta.extra:
            issues.append(
                _issue(
                    "warning",
                    ds,
                    None,
                    None,
                    f"metadata {key}: {meta.extra[key]!r} is not {expected} — kept as written (§5.2)",
                    _at_meta(ds, key),
                    Code.META_VALUE,
                )
            )
    if meta.scheme is not None and meta.scheme not in SCHEME_VALUES:
        issues.append(
            _issue(
                "warning",
                ds,
                None,
                None,
                f"unknown scheme {meta.scheme!r} (expected one of {SCHEME_VALUES})",
                _at_meta(ds, "scheme"),
                Code.META_SCHEME,
            )
        )
    if meta.theme is not None and meta.theme not in resources.themes:
        issues.append(
            _issue(
                "warning",
                ds,
                None,
                None,
                f"unknown theme {meta.theme!r} (provided: "
                f"{', '.join(sorted(resources.themes)) or 'none'}) — rendering falls back to the default",
                _at_meta(ds, "theme"),
                Code.META_THEME,
            )
        )
    if meta.layout is not None and meta.layout not in resources.layouts:
        issues.append(
            _issue(
                "warning",
                ds,
                None,
                None,
                f"unknown layout {meta.layout!r} (provided: "
                f"{', '.join(sorted(resources.layouts)) or 'none'}) — rendering falls back to the default",
                _at_meta(ds, "layout"),
                Code.META_LAYOUT,
            )
        )
    if meta.format is not None and meta.format not in FORMAT_VALUES:
        issues.append(
            _issue(
                "error",
                ds,
                None,
                None,
                f"unknown format {meta.format!r} (expected one of {FORMAT_VALUES})",
                _at_meta(ds, "format"),
                Code.META_FORMAT,
            )
        )
    if meta.version is not None and meta.version not in SUPPORTED_VERSIONS:
        issues.append(
            _issue(
                "error",
                ds,
                None,
                None,
                f"unsupported version {meta.version!r} (expected one of {SUPPORTED_VERSIONS})",
                _at_meta(ds, "version"),
                Code.META_VERSION,
            )
        )


def _validate_count(ds: Dataset, issues: list[Issue]) -> None:
    if ds.metadata is None or ds.metadata.count is None:
        return
    expected = ds.metadata.count
    actual = len(ds.rows)
    if expected != actual:
        issues.append(
            _issue(
                "warning",
                ds,
                None,
                None,
                f"metadata count {expected} != actual row count {actual}",
                _at_meta(ds, "count"),
                Code.DATASET_COUNT,
            )
        )


# ---------------------------------------------------------------------------
# Annotation checks (§10 — presentation metadata, never fatal)
# ---------------------------------------------------------------------------


def _validate_annotations(ds: Dataset, taxonomy: Taxonomy, issues: list[Issue]) -> None:
    for annotation in ds.annotations:
        _check_annotation(
            annotation, ds, None, "[dataset]", issues, taxonomy, _at_meta(ds, f"@{annotation.concept}")
        )
    for col in ds.columns:
        for annotation in col.annotations:
            _check_annotation(
                annotation, ds, col.name, "[column]", issues, taxonomy, _at_column(ds, col.name)
            )


def _check_annotation(
    annotation: Annotation,
    ds: Dataset,
    column: str | None,
    where: str,
    issues: list[Issue],
    taxonomy: Taxonomy,
    at: _At,
) -> None:
    concept = taxonomy.get(annotation.concept)
    if concept is None:
        issues.append(
            _issue(
                "warning",
                ds,
                column,
                None,
                f"{where} unknown concept @{annotation.concept} (kept, ignored by renderers)",
                at,
                Code.ANNOTATION_CONCEPT,
            )
        )
        return
    if concept.role is not None and column is not None:
        carrier = ds.column(column)
        if carrier is not None:
            rejection = _role_rejection(carrier.type_spec, concept.role)
            if rejection is not None:
                issues.append(
                    _issue(
                        "warning",
                        ds,
                        column,
                        None,
                        f"{where} @{concept.id} — {rejection}",
                        at,
                        Code.BINDING_COLUMN_TYPE,
                    )
                )
    for key, value in annotation.args.items():
        param = concept.param(key)
        if param is None:
            issues.append(
                _issue(
                    "warning",
                    ds,
                    column,
                    None,
                    f"{where} @{concept.id}: unknown argument {key!r}",
                    at,
                    Code.ANNOTATION_ARGUMENT,
                )
            )
            continue
        if value:
            rejection = param.rejection(value)
            if rejection is not None:
                issues.append(
                    _issue(
                        "warning",
                        ds,
                        column,
                        None,
                        f"{where} @{concept.id}: argument {key}={value!r} — {rejection}",
                        at,
                        Code.ANNOTATION_VALUE,
                    )
                )
            elif param.kind is ParamKind.COLUMN:
                for name in _column_names(value):
                    named = ds.column(name)
                    if named is None:
                        issues.append(
                            _issue(
                                "warning",
                                ds,
                                column,
                                None,
                                f"{where} @{concept.id}: argument {key}={value!r} — no such column in {ds.name!r}",
                                at,
                                Code.ANNOTATION_COLUMN,
                            )
                        )
                    elif param.role is not None:
                        shape = _role_rejection(named.type_spec, param.role)
                        if shape is not None:
                            issues.append(
                                _issue(
                                    "warning",
                                    ds,
                                    column,
                                    None,
                                    f"{where} @{concept.id}: argument {key}={value!r} — {shape}",
                                    at,
                                    Code.BINDING_COLUMN_TYPE,
                                )
                            )
    for param in concept.params:
        if param.required and param.name not in annotation.args:
            issues.append(
                _issue(
                    "warning",
                    ds,
                    column,
                    None,
                    f"{where} @{concept.id}: missing required argument {param.name!r}",
                    at,
                    Code.ANNOTATION_REQUIRED,
                )
            )


def _validate_value_cover(ds: Dataset, taxonomy: Taxonomy, issues: list[Issue]) -> None:
    """A ``value=`` must name a value its column can actually carry (§10.1 — the concept against the data).

    ``@ui.label(value=arm, …)``, ``@ui.marker(value=…)`` and ``@css.color(value=…)`` say *this cell
    value gets this label/marker/colour*.  A value no row carries — and no ``enum(...)`` declares, so it
    could still arrive — labels nothing: the annotation is silently inert.  Compared against the
    document's own literals (``write_cell``), so ``true``, ``null`` and quoting compare spelling-exact.
    """
    for col in ds.columns:
        ci = ds.column_index(col.name)
        if ci is None or not ds.rows:
            continue
        for annotation in col.annotations:
            value = annotation.arg("value")
            if not value:
                continue
            concept = taxonomy.get(annotation.concept)
            if concept is None:
                continue
            param = concept.param("value")
            if param is None or param.kind is not ParamKind.STR:
                continue
            spec = col.type_spec
            if spec.enum and value in spec.enum:
                continue
            canonical = {write_cell(row[ci], spec) for row in ds.rows}
            carried = canonical | {str(row[ci]) for row in ds.rows}
            if value in carried:
                continue
            issues.append(
                _issue(
                    "warning",
                    ds,
                    col.name,
                    None,
                    f"@{concept.id}: value {value!r} occurs in no row of {col.name!r} "
                    f"({_values_text(canonical)})",
                    _at_column(ds, col.name),
                    Code.ANNOTATION_VALUE_UNUSED,
                )
            )


def _values_text(canonical: set[str]) -> str:
    """The values a column does carry, in the document's own spelling (bounded — a column can be long)."""
    shown = ", ".join(repr(v) for v in sorted(canonical)[:_COVER_VALUES_SHOWN])
    rest = len(canonical) - _COVER_VALUES_SHOWN
    if rest > 0:
        return f"values: {shown}, +{rest} more"
    return f"values: {shown}" if shown else "no values"


def _column_names(value: str) -> tuple[str, ...]:
    """The column names a COLUMN-kind value names — a comma-separated list is several (§10.3)."""
    return tuple(part.strip() for part in value.split(",") if part.strip())


#: How many of a column's carried values a ``value_unused`` message prints before it counts the rest.
_COVER_VALUES_SHOWN = 6

#: The scalar types each column role reads; ``ColumnRole.EMBED`` reads the ``embed(…)`` form instead.
_ROLE_SCALARS: dict[ColumnRole, tuple[ScalarType, ...]] = {
    ColumnRole.NUMERIC: (ScalarType.INT, ScalarType.FLOAT),
    ColumnRole.BOOL: (ScalarType.BOOL,),
    ColumnRole.GLYPH: (ScalarType.STR,),
}

#: How a role reads in a message (the article is baked in: "needs a bool").
_ROLE_WORDS: dict[ColumnRole, str] = {
    ColumnRole.NUMERIC: "numeric (int or float)",
    ColumnRole.BOOL: "a bool",
    ColumnRole.GLYPH: "text (str)",
    ColumnRole.EMBED: "an embed(<syntax>)",
}


def _role_rejection(spec: TypeSpec, role: ColumnRole) -> str | None:
    """Why *spec* cannot serve *role*, or ``None`` when it can (§10 — a binding against the data shape)."""
    if role is not ColumnRole.EMBED:
        if spec.array:
            return f"needs one value per row, got the array column {_type_text(spec)}"
        if spec.scalar is not None and spec.scalar in _ROLE_SCALARS[role]:
            return None
    elif spec.embed is not None:
        return None
    return f"needs {_ROLE_WORDS[role]}, got {_type_text(spec)}"


def _type_text(spec: TypeSpec) -> str:
    """The declared type as the document spells it (for messages)."""
    if spec.embed is not None:
        return f"embed({spec.embed.syntax})"
    if spec.scalar is None:
        return "an inline object"
    if spec.array:
        return f"{spec.scalar.value}[]"
    if spec.enum:
        return f"enum({'|'.join(spec.enum)})"
    return spec.scalar.value


# ---------------------------------------------------------------------------
# Block checks (§10 — components bound to data)
# ---------------------------------------------------------------------------


def _validate_blocks(ds: Dataset, block_types: Mapping[str, BlockType], issues: list[Issue]) -> None:
    for block in ds.blocks:
        entry = block_types.get(block.type)
        if entry is None:
            issues.append(
                _issue(
                    "warning",
                    ds,
                    None,
                    None,
                    f"[block] unknown block type {block.type!r} (kept, ignored by renderers)",
                    (block.line, None),
                    Code.BLOCK_TYPE,
                )
            )
            continue
        _check_block(block, entry, ds, issues)


def _check_block(block: Block, entry: BlockType, ds: Dataset, issues: list[Issue]) -> None:
    where = f"[block {block.type}]"
    whole: _At = (block.line, None)
    for key, value in block.properties.items():
        at: _At = (block.property_lines.get(key, block.line), None)
        param = entry.property(key)
        if param is None:
            issues.append(
                _issue(
                    "warning",
                    ds,
                    None,
                    None,
                    f"{where} unknown property {key!r}",
                    at,
                    Code.BLOCK_PROPERTY,
                )
            )
            continue
        rejection = param.rejection(value)
        if rejection is not None:
            issues.append(
                _issue(
                    "warning",
                    ds,
                    None,
                    None,
                    f"{where} property {key}={value!r} — {rejection}",
                    at,
                    Code.BLOCK_VALUE,
                )
            )
        elif param.kind is ParamKind.COLUMN and value:
            # A column reference may be a comma-separated list (§10.3) — a
            # column name can never contain a comma, so splitting is safe and
            # a block plotting several series checks every one of them.
            for name in _column_names(value):
                named = ds.column(name)
                if named is None:
                    issues.append(
                        _issue(
                            "warning",
                            ds,
                            None,
                            None,
                            f"{where} property {key}={value!r} — no such column {name!r} in {ds.name!r}",
                            at,
                            Code.BLOCK_COLUMN,
                        )
                    )
                elif param.role is not None:
                    rejection = _role_rejection(named.type_spec, param.role)
                    if rejection is not None:
                        issues.append(
                            _issue(
                                "warning",
                                ds,
                                None,
                                None,
                                f"{where} property {key}={value!r} — {rejection}",
                                at,
                                Code.BINDING_COLUMN_TYPE,
                            )
                        )
    for param in entry.properties:
        if param.required and param.name not in block.properties:
            issues.append(
                _issue(
                    "warning",
                    ds,
                    None,
                    None,
                    f"{where} missing required property {param.name!r}",
                    whole,
                    Code.BLOCK_REQUIRED,
                )
            )


# ---------------------------------------------------------------------------
# Presentation checks (§10.7)
# ---------------------------------------------------------------------------


def _validate_glyphs(
    ds: Dataset,
    resources: Resources,
    taxonomy: Taxonomy,
    block_types: Mapping[str, BlockType],
    issues: list[Issue],
) -> None:
    """Warn when a glyph column names something no provider serves.

    A column is a glyph column when it is annotated (``@ui.icon``: its cells *are* names, or its
    ``name=`` fixes one) or when a presentation binding names it through a
    :attr:`~bdutils_mdtyparse.vocabulary.ColumnRole.GLYPH` role (``cards icon=…``, ``@ui.cards(icon=…)``).
    Forward-compatible by design: an unknown icon or emoji is a *warning*, and the renderer still
    prints the name — the document never breaks because a provider is missing.
    """
    union = {**resources.icons, **resources.emojis}
    warned: set[tuple[str, int]] = set()
    for col in ds.columns:
        specs = (
            ("ui.icon", resources.icons),
            ("ui.emoji", resources.emojis),
            ("ui.glyph", union),
        )
        for concept, index in specs:
            annotation = col.annotation(concept)
            if annotation is None:
                continue
            fixed = annotation.arg("name")
            if fixed:
                if fixed not in index:
                    issues.append(_glyph_issue(ds, col, concept, fixed))
                continue
            _warn_unknown_glyph_cells(ds, col, concept, index, warned, issues)
    for name, subject in _glyph_bindings(ds, taxonomy, block_types):
        bound = ds.column(name)
        if bound is not None:
            _warn_unknown_glyph_cells(ds, bound, subject, union, warned, issues)


def _warn_unknown_glyph_cells(
    ds: Dataset,
    col: Column,
    subject: str,
    index: Mapping[str, object],
    warned: set[tuple[str, int]],
    issues: list[Issue],
) -> None:
    """One warning per (column, row) whose value names no glyph in *index*, judged once."""
    ci = ds.column_index(col.name)
    if ci is None:
        return
    for ri, row in enumerate(ds.rows):
        value = row[ci]
        if not isinstance(value, str) or not value.strip():
            continue
        name = value.strip().strip(":")
        if name in index or (col.name, ri) in warned:
            continue
        warned.add((col.name, ri))
        issues.append(
            _issue(
                "warning",
                ds,
                col.name,
                ri,
                f"{subject} value {name!r} is not provided by any plugin "
                f"(known: {', '.join(sorted(index)) or 'none'})",
                _at_cell(ds, ri, ci),
                Code.GLYPH_UNKNOWN,
            )
        )


def _glyph_bindings(
    ds: Dataset, taxonomy: Taxonomy, block_types: Mapping[str, BlockType]
) -> Iterator[tuple[str, str]]:
    """``(column, subject)`` for every column a GLYPH-role argument or property binds.

    *subject* is what a message names — ``@ui.cards icon column 'cover'`` or
    ``[block cards] icon column 'cover'`` — so a finding points at the binding, not just the column.
    """
    for annotation in ds.annotations:
        concept = taxonomy.get(annotation.concept)
        if concept is None:
            continue
        for key, value in annotation.args.items():
            param = concept.param(key)
            if param is None or param.role is not ColumnRole.GLYPH or not value:
                continue
            for name in _column_names(value):
                yield name, f"@{concept.id} {key} column {name!r}"
    for block in ds.blocks:
        entry = block_types.get(block.type)
        if entry is None:
            continue
        for key, value in block.properties.items():
            param = entry.property(key)
            if param is None or param.role is not ColumnRole.GLYPH or not value:
                continue
            for name in _column_names(value):
                yield name, f"[block {block.type}] {key} column {name!r}"


def _glyph_issue(ds: Dataset, col: Column, concept: str, name: str) -> Issue:
    return _issue(
        "warning",
        ds,
        col.name,
        None,
        f"{concept} name {name!r} is not provided by any plugin",
        _at_column(ds, col.name),
        Code.GLYPH_UNKNOWN,
    )


def _validate_colours(ds: Dataset, issues: list[Issue]) -> None:
    """``@css.color`` with no ``value=``: every cell must name a colour token.

    That form says *the cell is the token name*, so a cell naming something
    else renders in the theme's text colour — a warning is the only signal the
    author gets.  (The per-value form's ``token=`` is enum-checked against the
    same list by the annotation-argument pass.)
    """
    for col in ds.columns:
        if not any(a.concept == "css.color" and not a.arg("value") for a in col.type_spec.annotations):
            continue
        ci = ds.column_index(col.name)
        if ci is None:
            continue
        for ri, row in enumerate(ds.rows):
            value = row[ci]
            if not isinstance(value, str) or not value.strip():
                continue
            token = value.strip()
            if token not in COLOR_TOKENS:
                issues.append(
                    _issue(
                        "warning",
                        ds,
                        col.name,
                        ri,
                        f"@css.color value {token!r} is not a theme colour token "
                        f"(known: {', '.join(COLOR_TOKENS)})",
                        _at_cell(ds, ri, ci),
                        Code.COLOR_TOKEN,
                    )
                )


def _validate_regexes(ds: Dataset, limits: ParseLimits, issues: list[Issue]) -> None:
    """Report a malformed or refused ``[regex]`` constraint once, per column.

    ``matches_regex`` treats an uncompilable pattern as "no match", so
    without this check a typo'd pattern would read as *every cell* being
    wrong.  One warning that names the pattern is the honest report. Under a
    screening profile (``limits.regex_screen``) a pattern too long, or with a
    shape that can backtrack catastrophically, is an error and is never run.
    """
    for col in ds.columns:
        pattern = col.type_spec.regex
        if pattern is None:
            continue
        refusal = _regex_refusal(pattern, limits.regex_pattern, limits.regex_screen)
        if refusal is not None:
            code = (
                Code.REGEX_UNSAFE
                if refusal != _TOO_LONG
                else f"{LIMIT_CODE_PREFIX}{Limit.REGEX_PATTERN.value}"
            )
            reason = f"is over {limits.regex_pattern} characters" if refusal == _TOO_LONG else refusal
            issues.append(
                _issue(
                    "error",
                    ds,
                    col.name,
                    None,
                    f"regex constraint refused for an untrusted document: {reason}",
                    _at_column(ds, col.name),
                    code,
                )
            )
            continue
        try:
            re.compile(pattern)
        except re.error as exc:
            issues.append(
                _issue(
                    "warning",
                    ds,
                    col.name,
                    None,
                    f"invalid regex constraint {pattern!r}: {exc}",
                    _at_column(ds, col.name),
                    Code.REGEX_INVALID,
                )
            )


#: The refusal reason for a pattern over the length limit (any other reason is the screen's text).
_TOO_LONG = "too long"


@functools.lru_cache(maxsize=512)
def _regex_refusal(pattern: str, max_chars: int, screen: bool) -> str | None:
    """Why a document's *pattern* may not be run, or ``None``. Cached: it is asked once per cell."""
    if screen and len(pattern) > max_chars:
        return _TOO_LONG
    return unsafe_regex_reason(pattern) if screen else None


def _validate_layouts(ds: Dataset, resources: Resources, issues: list[Issue]) -> None:
    """Warn when ``@ui.layout(mode=…)`` names a layout no provider declares."""
    annotation = ds.annotation("ui.layout")
    if annotation is None:
        return
    at = _at_meta(ds, "@ui.layout")
    mode = annotation.arg("mode")
    if mode and mode not in resources.layouts:
        issues.append(
            _issue(
                "warning",
                ds,
                None,
                None,
                f"unknown layout mode {mode!r} (provided: "
                f"{', '.join(sorted(resources.layouts)) or 'none'}) — the section keeps the page layout",
                at,
                Code.LAYOUT_MODE,
            )
        )
    columns = annotation.arg("columns")
    if columns and (not columns.isdigit() or not 1 <= int(columns) <= _COLUMNS_MAX):
        issues.append(
            _issue(
                "warning",
                ds,
                None,
                None,
                f"layout columns {columns!r} is out of range (expected 1-6)",
                at,
                Code.LAYOUT_COLUMNS,
            )
        )


# ---------------------------------------------------------------------------
# Value checks
# ---------------------------------------------------------------------------


def _validate_value(
    ds: Dataset,
    col: Column,
    ci: int,
    ri: int,
    value: object,
    issues: list[Issue],
    syntaxes: Mapping[str, Syntax],
    limits: ParseLimits,
) -> None:
    spec = col.type_spec
    value_label = _label(ds.name, col.name, ri)
    at = _at_cell(ds, ri, ci)

    # ── Sentinels vs optionality ────────────────────────────────────────
    if value is MISSING:
        if not spec.optional and spec.default is None:
            issues.append(
                _issue(
                    "error",
                    ds,
                    col.name,
                    ri,
                    f"{value_label}: empty cell in required column",
                    at,
                    Code.CELL_EMPTY,
                )
            )
        return

    if value is None:
        if not spec.optional:
            issues.append(
                _issue(
                    "error", ds, col.name, ri, f"{value_label}: null in required column", at, Code.CELL_NULL
                )
            )
        return

    if value is UNKNOWN or value is NA:
        # Sentinels pass through; no further checks
        return

    # ── Embedded content (§10.5) ────────────────────────────────────────
    if isinstance(value, Embed):
        _check_embed(value, syntaxes, ds, col.name, ri, f"{value_label}", issues, at, limits)
        return

    # ── Arrays ──────────────────────────────────────────────────────────
    if isinstance(value, list):
        for vi, el in enumerate(value):
            element_label = f"{value_label}[{vi}]"
            # An element follows the same rules as a cell (§4.6): `null`
            # needs an optional type, an empty element (a trailing comma)
            # is MISSING and needs one too.
            if el is MISSING:
                if not spec.optional:
                    issues.append(
                        _issue(
                            "error",
                            ds,
                            col.name,
                            ri,
                            f"{element_label}: empty array element in required column",
                            at,
                            Code.CELL_EMPTY,
                        )
                    )
                continue
            if el is None:
                if not spec.optional:
                    issues.append(
                        _issue(
                            "error",
                            ds,
                            col.name,
                            ri,
                            f"{element_label}: null in required column",
                            at,
                            Code.CELL_NULL,
                        )
                    )
                continue
            if el is UNKNOWN or el is NA:
                continue
            _check_scalar(ds, col, ri, el, spec, issues, element_label, at, limits)
        return

    # ── Inline objects ──────────────────────────────────────────────────
    if isinstance(value, dict) and spec.inline is not None:
        for field_name, field_val in value.items():
            fspec = spec.inline.get(field_name)
            if fspec is None:
                continue
            _check_value_scalar(
                ds, col, ri, field_val, fspec, issues, f"{value_label}.{field_name}", at, limits
            )
        return

    # ── Scalar ──────────────────────────────────────────────────────────
    _check_scalar(ds, col, ri, value, spec, issues, value_label, at, limits)


def _check_scalar(
    ds: Dataset,
    col: Column,
    ri: int,
    value: object,
    spec: TypeSpec,
    issues: list[Issue],
    label: str,
    at: _At,
    limits: ParseLimits,
) -> None:
    _check_value_scalar(ds, col, ri, value, spec, issues, label, at, limits)


def _check_value_scalar(
    ds: Dataset,
    col: Column,
    ri: int,
    value: object,
    spec: TypeSpec,
    issues: list[Issue],
    label: str,
    at: _At,
    limits: ParseLimits,
) -> None:
    # ── Enum ────────────────────────────────────────────────────────────
    if spec.enum is not None:
        str_val = str(value)
        if str_val not in spec.enum:
            issues.append(
                _issue(
                    "error",
                    ds,
                    col.name,
                    ri,
                    f"{label}: {str_val!r} not in enum {spec.enum}",
                    at,
                    Code.TYPE_ENUM,
                )
            )

    # ── Range ───────────────────────────────────────────────────────────
    if spec.range is not None and is_numeric(value):
        lo, hi = spec.range
        if not (lo <= value <= hi):  # type: ignore[operator]
            issues.append(
                _issue(
                    "error",
                    ds,
                    col.name,
                    ri,
                    f"{label}: {value} out of range [{lo}..{hi}]",
                    at,
                    Code.TYPE_RANGE,
                )
            )

    # ── Regex ───────────────────────────────────────────────────────────
    if spec.regex is not None and _regex_refusal(spec.regex, limits.regex_pattern, limits.regex_screen):
        return  # reported once, per column, by _validate_regexes — and never run
    if spec.regex is not None and isinstance(value, str) and len(value) > limits.regex_subject:
        issues.append(
            _issue(
                "error",
                ds,
                col.name,
                ri,
                f"{label}: a value of {len(value)} characters is too long to check against /{spec.regex}/",
                at,
                f"{LIMIT_CODE_PREFIX}{Limit.REGEX_SUBJECT.value}",
            )
        )
        return
    if spec.regex is not None and not matches_regex(value, spec.regex):
        issues.append(
            _issue(
                "error",
                ds,
                col.name,
                ri,
                f"{label}: {value!r} does not match /{spec.regex}/",
                at,
                Code.TYPE_REGEX,
            )
        )


# ---------------------------------------------------------------------------
# Embedded content checks (§10.5 — typed payloads)
# ---------------------------------------------------------------------------


def _validate_embeds(
    ds: Dataset, syntaxes: Mapping[str, Syntax], issues: list[Issue], limits: ParseLimits
) -> None:
    for embed in ds.embeds:
        _check_embed(
            embed, syntaxes, ds, None, None, f"[embed {embed.syntax}]", issues, (embed.line, None), limits
        )


def _check_embed(
    embed: Embed,
    syntaxes: Mapping[str, Syntax],
    ds: Dataset,
    column: str | None,
    row: int | None,
    where: str,
    issues: list[Issue],
    at: _At,
    limits: ParseLimits,
) -> None:
    if embed.syntax not in syntaxes:
        issues.append(
            _issue(
                "warning",
                ds,
                column,
                row,
                f"{where} unknown syntax {embed.syntax!r} — declare it with a plugin to type this payload",
                at,
                Code.EMBED_SYNTAX,
            )
        )
    try:
        embed.to_bytes(limits=limits)
    except LimitError as exc:
        issues.append(
            _issue(Severity.ERROR, ds, column, row, f"{where} payload is refused: {exc}", at, exc.code)
        )
    except MdtyError as exc:
        issues.append(
            _issue(
                "warning", ds, column, row, f"{where} payload does not decode: {exc}", at, Code.EMBED_DECODE
            )
        )


# ---------------------------------------------------------------------------
# Referential integrity
# ---------------------------------------------------------------------------


def _validate_fks(document: Document, ds_index: dict[str, Dataset], issues: list[Issue]) -> None:
    for ds in document.datasets:
        for ci, col in enumerate(ds.columns):
            fk = col.type_spec.fk
            if fk is None:
                continue
            ref_table, ref_col = fk
            ref_ds = ds_index.get(ref_table)
            if ref_ds is None:
                issues.append(
                    _issue(
                        "error",
                        ds,
                        col.name,
                        None,
                        f"foreign key target {ref_table!r} not found in document",
                        _at_column(ds, col.name),
                        Code.FK_TABLE,
                    )
                )
                continue
            ref_col_idx = next((i for i, c in enumerate(ref_ds.columns) if c.name == ref_col), None)
            if ref_col_idx is None:
                issues.append(
                    _issue(
                        "error",
                        ds,
                        col.name,
                        None,
                        f"foreign key target column {ref_col!r} not found in {ref_table!r}",
                        _at_column(ds, col.name),
                        Code.FK_COLUMN,
                    )
                )
                continue
            ref_values = {_fk_key(row[ref_col_idx]) for row in ref_ds.rows}
            for ri, row in enumerate(ds.rows):
                value = row[ci]
                # An array column references once per element; any other value, once.
                for val in value if isinstance(value, list) else [value]:
                    if val is MISSING or val is None or val is UNKNOWN or val is NA:
                        continue
                    if _fk_key(val) not in ref_values:
                        issues.append(
                            _issue(
                                "error",
                                ds,
                                col.name,
                                ri,
                                f"value {val!r} not found in {ref_table}.{ref_col}",
                                _at_cell(ds, ri, ci),
                                Code.FK_VALUE,
                            )
                        )


def _fk_key(value: object) -> object:
    """A hashable stand-in for a cell value — arrays and objects have no hash of their own."""
    if isinstance(value, (list, dict)):
        return ("composite", json.dumps(value, sort_keys=True, default=str))
    return value


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _label(ds_name: str, col_name: str, ri: int) -> str:
    return f"[{ds_name}] row {ri + 1}, {col_name}"


__all__ = ["Issue", "validate"]
