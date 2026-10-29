"""TMD data models — :class:`Column`, :class:`Dataset`, :class:`Document`, :class:`Metadata`.

Plain dataclasses (not pydantic) so sentinel ``object()`` values flow
through freely.  JSON serialisation is handled by :func:`to_jsonable`.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeVar

from ..exceptions import MdtyError, MdtyTypeError
from .annotations import Annotation, first_annotation, parse_annotation
from .embeds import Embed
from .issue import Issue
from .prose import Prose
from .sentinels import SENTINELS
from .types import TypeSpec

T = TypeVar("T")
"""The model :meth:`Dataset.records` builds — any callable taking keyword arguments (mdtyparse imports no
validation library; a dataclass, a plain class or a pydantic model all fit)."""


@dataclass
class Metadata:
    """Dataset metadata from the blockquote (or frontmatter).

    ``format`` and ``version`` are always validated against the enum
    constraints (§1 deterministic file start) during :func:`validate`.
    ``@``-prefixed lines are annotations (§10) — presentation concepts that
    attach to the dataset.
    """

    format: str | None = None
    version: str | None = None
    description: str | None = None
    source: str | None = None
    count: int | None = None
    schema_url: str | None = None
    generated: str | None = None
    required: bool | None = None
    template: str | None = None
    """``> template: name`` — the template this dataset extends (§10.6)."""
    theme: str | None = None
    """``> theme: id`` — the palette to render with (§10.7); unknown ids fall back."""
    scheme: str | None = None
    """``> scheme: auto|light|dark`` — which palette side to prefer."""
    layout: str | None = None
    """``> layout: id`` — the page layout (§10.10); unknown ids fall back."""
    extra: dict[str, str] = field(default_factory=dict)
    annotations: list[Annotation] = field(default_factory=list)
    line: int = field(default=0, compare=False, repr=False)
    """1-based source line the metadata starts on (``0`` = unknown / built in memory)."""
    key_lines: dict[str, int] = field(default_factory=dict, compare=False, repr=False)
    """1-based source line per key (``"theme"``, ``"@ui.table"`` for an annotation's first line) — diagnostics only."""

    @classmethod
    def from_lines(cls, lines: list[str], *, line_numbers: Sequence[int] | None = None) -> Metadata:
        """Build a :class:`Metadata` from raw blockquote/frontmatter lines.

        Annotation lines (``@ui.table(group=year)``) attach concepts to the
        dataset; everything else is a ``key: value`` pair.  ``schema`` is
        mapped to ``schema_url`` (keyword clash avoided); unknown keys land
        in :attr:`extra` (forward-compatible).

        A line that is neither — a stray ``> quote`` in a Markdown document —
        is prose and is ignored (§5.2).  A ``count`` or ``required`` value
        that does not fit its declared type is **kept** in :attr:`extra` and
        reported by the validator: dropping the author's text silently would
        be worse than a warning.

        *line_numbers* (one 1-based source line per entry of *lines*, when the
        caller knows them) fills :attr:`line` / :attr:`key_lines` and the
        position of a malformed annotation's error; without it nothing
        changes.
        """
        meta = cls()
        if line_numbers:
            meta.line = line_numbers[0]
        for index, line in enumerate(lines):
            number = line_numbers[index] if line_numbers is not None else None
            text = line.strip()
            if not text or text.startswith("%%"):
                continue
            if text.startswith("@"):
                try:
                    annotation, consumed = parse_annotation(text)
                    if consumed != len(text):
                        raise MdtyTypeError(
                            f"unexpected text after annotation in metadata line: {text[consumed:]!r}"
                        )
                except MdtyTypeError as exc:
                    if number is not None:
                        exc.locate(number)
                    raise
                meta.annotations.append(annotation)
                if number is not None:
                    meta.key_lines.setdefault(f"@{annotation.concept}", number)
                continue
            key, sep, value = text.partition(":")
            if not sep:
                # Not a `key: value` line — prose, not metadata (§5.2).
                continue
            key = key.strip()
            value = value.strip()
            if not key:
                continue
            if number is not None:
                meta.key_lines[key] = number
            if key == "schema":
                meta.schema_url = value
            elif key in ("format", "version", "description", "source", "generated"):
                setattr(meta, key, value)
            elif key == "template":
                meta.template = value or None
            elif key in ("theme", "scheme", "layout"):
                setattr(meta, key, value or None)
            elif key == "count":
                if value.isdigit():
                    meta.count = int(value)
                else:
                    meta.extra[key] = value
            elif key == "required":
                lowered = value.lower()
                if lowered in ("true", "1", "yes"):
                    meta.required = True
                elif lowered in ("false", "0", "no"):
                    meta.required = False
                else:
                    meta.extra[key] = value
            else:
                meta.extra[key] = value
        return meta


@dataclass
class Column:
    """A single column definition from the header row.

    ``origin`` records which template supplied the definition (§10.6) and
    ``inherited`` whether the definition came *verbatim* from it (a bare
    column name, or a kept one) — which is exactly the form the writer
    re-emits, so ``Document → mdty → Document`` round-trips.
    """

    name: str
    type_spec: TypeSpec
    origin: str | None = None
    inherited: bool = False
    line: int = field(default=0, compare=False, repr=False)
    """1-based source line of the header cell that declared the column (``0`` = unknown)."""
    col: int = field(default=0, compare=False, repr=False)
    """1-based character offset of that header cell's content on :attr:`line` (``0`` = unknown)."""

    @property
    def annotations(self) -> tuple[Annotation, ...]:
        """Presentation annotations attached to this column (§10)."""
        return self.type_spec.annotations

    def annotation(self, concept: str) -> Annotation | None:
        """The first annotation on this column with *concept*, if any."""
        return first_annotation(self.type_spec.annotations, concept)

    @property
    def label(self) -> str:
        """Human heading — the ``"description"`` modifier when present, else the name."""
        return self.type_spec.description or self.name


@dataclass
class Block:
    """A fenced block inside a dataset section — a component instance (§10).

    ``type`` is the block-type id from the fence info string (``timeline``,
    ``pricing-table`` …).  ``properties`` are the parsed ``key: value`` body
    lines — the block's data binding, checked against the block type's
    declared properties; ``body`` keeps the raw body for renderers that want
    free text; ``line`` is the 1-based source line (diagnostics).
    """

    type: str
    properties: dict[str, str] = field(default_factory=dict)
    body: str = ""
    line: int = 0
    property_lines: dict[str, int] = field(default_factory=dict, compare=False, repr=False)
    """1-based source line per property key — diagnostics only (empty for a block built in memory)."""

    def to_jsonable(self) -> dict[str, object]:
        return {"type": self.type, "properties": dict(self.properties)}


@dataclass
class Template:
    """A named set of column definitions that datasets and templates extend (§10.6).

    A template is declared with a fenced ``template(...)`` block; its body is
    the same grammar as a table header (``name: type`` per line, or a bare
    ``name`` to inherit the parent's definition) plus dataset-level
    ``@annotations``.  ``columns`` is the *effective* set — the parent's
    shape followed by this template's own, already merged.
    """

    name: str
    columns: list[Column] = field(default_factory=list)
    annotations: tuple[Annotation, ...] = ()
    extends: str | None = None
    merge: str = "override"
    line: int = 0

    def column(self, name: str) -> Column | None:
        """Look up an effective column by name."""
        return next((c for c in self.columns if c.name == name), None)


@dataclass(frozen=True, slots=True)
class MergeNote:
    """A finding from template resolution (a merge-strategy conflict).

    Collected while parsing and turned into validation :class:`Issue`s —
    ``keep`` drops a declaration (warning), ``error`` reports a redeclaration
    (error).
    """

    severity: str  # "error" | "warning"
    message: str
    dataset: str | None = None
    line: int | None = field(default=None, compare=False)
    """1-based source line of the declaration the note is about, when known."""


@dataclass
class Include:
    """A ``include(<ref>[, only=A|B][, as=Name])`` fence — another document's sections, by reference (§2.6).

    ``ref`` is ``<scheme>:<opaque>[@<range>]`` and is never fetched by the parser: resolving it is a
    host concern (a resolver that knows the platform's stores). ``binds`` are the fence body's
    ``key: value`` lines, in order.
    """

    ref: str
    only: tuple[str, ...] = ()
    as_name: str | None = None
    binds: dict[str, str] = field(default_factory=dict)
    line: int = field(default=0, compare=False)
    """1-based source line of the opening fence (``0`` = built in memory)."""


#: The default of ``include_policy`` — whether a document's includes may be expanded.
INCLUDE_POLICY_ALLOW = "allow"
INCLUDE_POLICY_DENY = "deny"
INCLUDE_POLICIES = (INCLUDE_POLICY_ALLOW, INCLUDE_POLICY_DENY)


@dataclass(frozen=True, slots=True)
class DocMeta:
    """The document-level metadata keys of §5.3, typed — a *view* over :class:`Metadata`.

    Nothing here is stored separately: the values live in the metadata blockquote (frontmatter) as
    ``key: value`` lines, and unknown or malformed ones stay in :attr:`Metadata.extra` for the
    validator. ``authors`` is the comma list split; ``kind_version`` is ``None`` unless it is a
    non-negative integer.
    """

    title: str | None = None
    kind: str | None = None
    kind_version: int | None = None
    lang: str | None = None
    authors: tuple[str, ...] = ()
    created: str | None = None
    updated: str | None = None
    generator: str | None = None
    id: str | None = None
    base: str | None = None
    include_policy: str = INCLUDE_POLICY_ALLOW

    @classmethod
    def of(cls, meta: Metadata | None) -> DocMeta:
        """The typed view of *meta* (all defaults for ``None``)."""
        if meta is None:
            return cls()
        extra = meta.extra
        raw_version = extra.get("kind_version", "")
        return cls(
            title=extra.get("title") or None,
            kind=extra.get("kind") or None,
            kind_version=int(raw_version) if raw_version.isdigit() else None,
            lang=extra.get("lang") or None,
            authors=tuple(part.strip() for part in extra.get("authors", "").split(",") if part.strip()),
            created=extra.get("created") or None,
            updated=extra.get("updated") or None,
            generator=extra.get("generator") or None,
            id=extra.get("id") or None,
            base=extra.get("base") or None,
            include_policy=extra.get("include_policy") or INCLUDE_POLICY_ALLOW,
        )


type Item = Prose | Block | Embed | Include
"""One ordered content item of a section: prose, a block, an embed or an include."""


@dataclass(frozen=True, slots=True)
class SectionContent:
    """A section's items in document order, split around its table (see :meth:`Dataset.content`)."""

    before_table: tuple[Item, ...] = ()
    after_table: tuple[Item, ...] = ()

    def __iter__(self):
        yield from self.before_table
        yield from self.after_table


@dataclass
class Dataset:
    """One ``# Name`` → table block inside a TMD document."""

    name: str
    columns: list[Column] = field(default_factory=list)
    rows: list[list[object]] = field(default_factory=list)
    description: list[str] = field(default_factory=list)
    metadata: Metadata | None = None
    blocks: list[Block] = field(default_factory=list)
    embeds: list[Embed] = field(default_factory=list)
    line: int = field(default=0, compare=False, repr=False)
    """1-based source line of the ``# Name`` header (``0`` = unknown / built in memory)."""
    end_line: int = field(default=0, compare=False, repr=False)
    """1-based last source line of the section (``0`` = unknown / built in memory)."""
    id: str = field(default="", compare=False)
    """The section's stable anchor id (``> id:`` or the slug of its name); filled by :func:`bdutils_mdtyparse.ids.assign_ids`."""
    source_ref: str | None = field(default=None, compare=False)
    """The include reference this section was spliced from (:func:`bdutils_mdtyparse.includes.expand`), or
    ``None`` for a section the document itself declares.  Diagnostics only: findings about the section name
    it as their ``source``, and the writer never emits it."""
    items: list[Item] = field(default_factory=list, compare=False, repr=False)
    """The section's content **in document order**: prose, and the very :class:`Block` / :class:`Embed`
    objects of :attr:`blocks` / :attr:`embeds`, and includes. ``blocks`` and ``embeds`` remain the typed
    indexes (and the way to build a section in memory); :meth:`content` reconciles the two."""
    table_at: int | None = field(default=None, compare=False, repr=False)
    """How many of :attr:`items` come before the table (``None`` = all of them follow it)."""
    row_positions: list[list[tuple[int, int]]] = field(default_factory=list, compare=False, repr=False)
    """Per data row, per cell: the 1-based ``(line, column)`` its content starts at.
    Filled by the parser; a document built in memory leaves it empty (consumers must not assume
    it is as long as :attr:`rows`)."""

    def cell_position(self, row: int, column: int) -> tuple[int, int] | None:
        """1-based ``(line, column)`` of a data cell (0-based indexes), or ``None`` when unknown."""
        if 0 <= row < len(self.row_positions) and 0 <= column < len(self.row_positions[row]):
            return self.row_positions[row][column]
        return None

    @property
    def annotations(self) -> tuple[Annotation, ...]:
        """Dataset-level annotations (from the metadata blockquote, §10)."""
        return tuple(self.metadata.annotations) if self.metadata is not None else ()

    def annotation(self, concept: str) -> Annotation | None:
        """The first dataset-level annotation with *concept*, if any."""
        return first_annotation(self.annotations, concept)

    def column(self, name: str) -> Column | None:
        """Look up a column by name."""
        return next((c for c in self.columns if c.name == name), None)

    def column_index(self, name: str) -> int | None:
        """Index of the column named *name*, or ``None``."""
        return next((i for i, c in enumerate(self.columns) if c.name == name), None)

    def content(self) -> SectionContent:
        """The section's items in document order, around its table.

        :attr:`items` supplies the order; :attr:`blocks` and :attr:`embeds` decide membership — an
        item removed from those lists is dropped, one appended to them after parsing follows the
        rest. So a section built in memory (blocks and embeds only) and a parsed one write the same way.
        """
        live = {id(item) for item in (*self.blocks, *self.embeds)}
        seen: set[int] = set()
        ordered: list[tuple[bool, Item]] = []
        for index, item in enumerate(self.items):
            if isinstance(item, (Block, Embed)):
                if id(item) not in live:
                    continue
                seen.add(id(item))
            ordered.append((self.table_at is not None and index < self.table_at, item))
        before = tuple(item for early, item in ordered if early)
        after = [item for early, item in ordered if not early]
        after.extend(item for item in (*self.blocks, *self.embeds) if id(item) not in seen)
        return SectionContent(before, tuple(after))

    @property
    def prose(self) -> tuple[Prose, ...]:
        """The section's prose runs, in order."""
        return tuple(item for item in self.content() if isinstance(item, Prose))

    @property
    def includes(self) -> tuple[Include, ...]:
        """The section's include fences, in order."""
        return tuple(item for item in self.content() if isinstance(item, Include))

    def records(self, model: Callable[..., T], *, rename: Mapping[str, str] | None = None) -> list[T]:
        """One *model* per data row, each column passed as a keyword argument — row binding (§4.1).

        ``Ticket(**{"key": "OPS-1", "title": "Fix"})``: the keyword names are the column names, so a column
        whose name is not a Python identifier is mapped through *rename* (``{"Key points": "key_points"}``).
        An empty cell, ``null``, unknown or n/a is passed as ``None`` — a model holds no sentinel; read
        :attr:`rows` directly when the difference matters.
        """
        fields = self.binding_fields(rename=rename)
        return [model(**dict(zip(fields, row, strict=True))) for row in self.binding_rows()]

    def binding_fields(self, *, rename: Mapping[str, str] | None = None) -> tuple[str, ...]:
        """The keyword each column binds to — its name, or *rename*'s spelling of it."""
        names = tuple((rename or {}).get(column.name, column.name) for column in self.columns)
        for column, name in zip(self.columns, names, strict=True):
            if not name.isidentifier():
                msg = (
                    f"dataset {self.name!r}: column {column.name!r} does not bind to a keyword argument "
                    f"({name!r} is not a Python identifier) — pass rename={{{column.name!r}: '...'}}"
                )
                raise MdtyError(msg)
        return names

    def binding_rows(self) -> list[list[object]]:
        """The data rows with sentinels spelled ``None`` — what :meth:`records` hands a model."""
        return [
            [None if any(cell is sentinel for sentinel in SENTINELS) else cell for cell in row]
            for row in self.rows
        ]


@dataclass
class Document:
    """A fully-parsed TMD file — an optional preamble, then ordered **sections**.

    ``datasets`` holds every section (``# Name``) in order, with or without a table: a section
    *is* a :class:`Dataset` (§2.2) whose :attr:`~Dataset.items` carry its prose, blocks, embeds
    and includes in document order. ``preamble`` is the prose before the first section.
    ``templates`` holds the templates declared in the file, in declaration order (they are
    document-scoped, §10.6); ``template_notes`` the merge findings resolution produced and
    ``parse_notes`` what the parser noticed besides, as findings (an unclosed code fence, a duplicate id …).

    ``metadata`` is the document's leading metadata (frontmatter and the blockquotes before the
    first section). When a first section exists it is that section's own metadata — the very same
    object, as it always was — so ``metadata`` only adds a home for a document with no sections.
    """

    datasets: list[Dataset] = field(default_factory=list)
    templates: dict[str, Template] = field(default_factory=dict)
    template_notes: list[MergeNote] = field(default_factory=list)
    preamble: list[Prose] = field(default_factory=list, compare=False)
    metadata: Metadata | None = field(default=None, compare=False)
    parse_notes: list[Issue] = field(default_factory=list, compare=False)

    @property
    def sections(self) -> list[Dataset]:
        """The ordered sections — the document-layer name for :attr:`datasets` (the same list)."""
        return self.datasets

    @property
    def leading_metadata(self) -> Metadata | None:
        """The document-level metadata: :attr:`metadata`, else the first section's."""
        if self.metadata is not None:
            return self.metadata
        return self.datasets[0].metadata if self.datasets else None

    @property
    def meta(self) -> DocMeta:
        """The typed document-level keys (§5.3) of :attr:`leading_metadata`."""
        return DocMeta.of(self.leading_metadata)

    @property
    def includes(self) -> tuple[Include, ...]:
        """Every include fence of the document, in order."""
        return tuple(include for section in self.datasets for include in section.includes)

    def section(self, name: str) -> Dataset | None:
        """The first section called *name*, or ``None``."""
        return next((ds for ds in self.datasets if ds.name == name), None)

    def bind(
        self,
        models: Mapping[str, Callable[..., T]],
        *,
        rename: Mapping[str, Mapping[str, str]] | None = None,
    ) -> dict[str, list[T]]:
        """Bind each named section to its model — the whole-kind read (§4.1).

        ``doc.bind({"Meeting": Meeting, "Topics": Topic})``: a named section that does not exist is an error
        (a kind's document is not missing its own sections), sentinels bind as ``None``, and *rename* maps
        columns per section exactly as :meth:`Dataset.records` does.
        """
        bound: dict[str, list[T]] = {}
        for name, model in models.items():
            ds = self.section(name)
            if ds is None:
                msg = f"bind: the document has no section {name!r} (sections: {self.section_names()})"
                raise MdtyError(msg)
            bound[name] = ds.records(model, rename=(rename or {}).get(name))
        return bound

    def section_names(self) -> str:
        """The document's section names, comma-separated — for an error message."""
        return ", ".join(repr(ds.name) for ds in self.datasets) or "none"


# ---------------------------------------------------------------------------
# JSON serialisation (sends output via CLI / API)
# ---------------------------------------------------------------------------


def _sentinel_to_str(val: object) -> object:
    from .sentinels import MISSING, NA, UNKNOWN

    if val is None:
        return None
    if val is MISSING:
        return "MISSING"
    if val is UNKNOWN:
        return "UNKNOWN"
    if val is NA:
        return "N/A"
    if isinstance(val, Embed):
        return val.to_jsonable()
    if isinstance(val, float):
        import math

        if math.isnan(val):
            return "nan"
    if isinstance(val, dict):
        return {k: _sentinel_to_str(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_sentinel_to_str(v) for v in val]
    return val


def _annotations_to_jsonable(annotations: Sequence[Annotation]) -> list[dict[str, object]]:
    return [a.to_jsonable() for a in annotations]


def _metadata_to_jsonable(meta: Metadata | None) -> dict[str, object] | None:
    if meta is None:
        return None
    return {
        "format": meta.format,
        "version": meta.version,
        "description": meta.description,
        "source": meta.source,
        "count": meta.count,
        "schema": meta.schema_url,
        "generated": meta.generated,
        "required": meta.required,
        "theme": meta.theme,
        "scheme": meta.scheme,
        "layout": meta.layout,
        "extra": dict(meta.extra),
        "annotations": _annotations_to_jsonable(meta.annotations),
    }


def to_jsonable(doc: Document) -> list[dict[str, Any]]:
    """Convert a :class:`Document` to a JSON-serialisable list of dicts.

    Each dict is ``{"name": ..., "metadata": ..., "columns": [...], "rows":
    [...]}``; columns and datasets carry their ``annotations`` (§10).
    Sentinels are mapped to their string names.
    """
    out: list[dict[str, Any]] = []
    for ds in doc.datasets:
        rows_out: list[list[object]] = []
        for row in ds.rows:
            rows_out.append([_sentinel_to_str(v) for v in row])
        out.append(
            {
                "name": ds.name,
                "description": ds.description,
                "metadata": _metadata_to_jsonable(ds.metadata),
                "template": ds.metadata.template if ds.metadata is not None else None,
                "annotations": _annotations_to_jsonable(ds.annotations),
                "blocks": [b.to_jsonable() for b in ds.blocks],
                "embeds": [e.to_jsonable() for e in ds.embeds],
                "columns": [
                    {
                        "name": c.name,
                        "scalar": c.type_spec.scalar.value if c.type_spec.scalar else None,
                        "optional": c.type_spec.optional,
                        "array": c.type_spec.array,
                        "enum": c.type_spec.enum,
                        "default": c.type_spec.default,
                        "description": c.type_spec.description,
                        "origin": c.origin,
                        "inherited": c.inherited,
                        "annotations": _annotations_to_jsonable(c.annotations),
                    }
                    for c in ds.columns
                ],
                "rows": rows_out,
            }
        )
    return out


__all__ = [
    "INCLUDE_POLICIES",
    "INCLUDE_POLICY_ALLOW",
    "INCLUDE_POLICY_DENY",
    "Block",
    "Column",
    "Dataset",
    "DocMeta",
    "Document",
    "Include",
    "Item",
    "MergeNote",
    "Metadata",
    "SectionContent",
    "Template",
    "to_jsonable",
]
