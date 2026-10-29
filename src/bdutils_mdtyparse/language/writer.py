"""Canonical writer — :class:`~bdutils_mdtyparse.models.Document` → Typed Markdown (§9).

``mdty convert --to mdty`` writes a document back out in canonical source
form: the metadata blockquote first (``format``/``version`` first when they
are declared), template declarations, then datasets with typed header rows,
fenced blocks and embeds.  Parsing the output yields the same document — the
writer round-trips; comments are the one exception, because they are guidance
for readers, not data.

Source *form* is reconstructed where it carries meaning: a column a template
supplied verbatim (``Column.inherited``) is written as a **bare name** again,
so re-parsing inherits the same definition — and the same ``origin`` — from
the same template.

Representation choices the writer makes, per value:

| Value | Written as |
|---|---|
| ``MISSING`` / ``None`` / ``UNKNOWN`` / ``NA`` | ``''`` / ``null`` / ``UNKNOWN`` / ``N/A`` |
| string needing protection (padding, sentinels, newlines, edge quotes) | ``"quoted"`` (newlines as the ``\\n`` escape) |
| ``|`` ``\\`` backtick in a plain string | escaped (``\\|``, ``\\\\``, ``\\``` ) |
| array | comma-separated, elements quoted when they contain commas |
| inline object | ``{field: value, …}`` |
| embedded content | the payload's wire form, verbatim |
"""

import datetime as _dt
import json
import uuid as _uuid

from .annotations import Annotation
from .embeds import Embed
from .fences import INCLUDE_ID, INCLUDE_ONLY_SEPARATOR
from .lexer import fence_for
from .models import Block, Column, Dataset, Document, Include, Item, Metadata, Template
from .prose import Prose
from .sentinels import MISSING, NA, UNKNOWN
from .types import ScalarType, TypeSpec

#: A string that may be written bare after escaping, and the characters that
#: must be escaped inside a cell (``\\n`` is the single-line newline escape).
_RESERVED_LITERALS = frozenset({"null", "UNKNOWN", "N/A", "nan"})
_ESCAPES = (("\\", "\\\\"), ("|", "\\|"), ("`", "\\`"), ("\n", "\\n"))

#: ``format: tmd`` is a deprecated alias for ``mdty`` (§5.1): read, never written.
DEPRECATED_FORMAT = "tmd"
DEPRECATED_FORMAT_REPLACEMENT = "mdty"


def write_document(document: Document, options: object = None) -> str:
    """Serialise *document* to canonical Typed Markdown.

    ``options`` is accepted (and ignored) so the function is a drop-in
    converter for :data:`bdutils_mdtyparse.plugins.base.Converter`.

    Prose is written exactly as it was read, in the place it was read: the document's preamble, then
    each section's prose, blocks, embeds and includes in order, around its table. Writing the result
    again changes nothing (§9.2).
    """
    chunks: list[str] = []
    for template in document.templates.values():
        chunks.append(_write_template(template))
    first = document.datasets[0] if document.datasets else None
    leading = document.metadata
    # The leading metadata goes ahead of the preamble — it must still start the document's text — and
    # the first section then does not repeat it.
    hoisted = leading is not None and (
        first is None or bool(document.preamble) or leading is not first.metadata
    )
    if hoisted and leading is not None:
        chunks.append("\n".join(write_metadata(leading)))
    chunks.extend(prose.source for prose in document.preamble)
    for index, dataset in enumerate(document.datasets):
        chunks.append(
            write_dataset(dataset, skip_metadata=index == 0 and hoisted and dataset.metadata is leading)
        )
    return "\n\n".join(chunk for chunk in chunks if chunk) + "\n"


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------


def _write_template(template: Template) -> str:
    arguments = [template.name]
    if template.extends is not None:
        arguments.append(f"extends={template.extends}")
    arguments.append(f"merge={template.merge}")
    lines = [f"```template({', '.join(arguments)})"]
    for column in template.columns:
        lines.append(column.name if column.inherited else f"{column.name}: {write_type(column.type_spec)}")
    for annotation in template.annotations:
        lines.append(write_annotation(annotation))
    lines.append("```")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Datasets
# ---------------------------------------------------------------------------


def write_dataset(dataset: Dataset, *, skip_metadata: bool = False) -> str:
    lines: list[str] = []
    if dataset.metadata is not None and not skip_metadata:
        meta_lines = write_metadata(dataset.metadata)
        if meta_lines:
            lines.extend(meta_lines)
            lines.append("")
    lines.append(f"# {dataset.name}")
    if dataset.description:
        lines.append("")
        lines.extend(f"- {line}" for line in dataset.description)
    content = dataset.content()
    for item in content.before_table:
        lines.append("")
        lines.append(_write_item(item))
    # A fenced-only section (embeds, blocks, no table) has no columns and must
    # not grow a header row — an empty one would re-parse as a parse error.
    if dataset.columns:
        lines.append("")
        lines.append("| " + " | ".join(write_column(column) for column in dataset.columns) + " |")
        lines.append("|" + "|".join("---" for _ in dataset.columns) + "|")
        for row in dataset.rows:
            cells = [
                write_cell(value, column.type_spec)
                for value, column in zip(row, dataset.columns, strict=True)
            ]
            lines.append("| " + " | ".join(cells) + " |")
    for item in content.after_table:
        lines.append("")
        lines.append(_write_item(item))
    return "\n".join(lines)


def _write_item(item: Item) -> str:
    """One content item of a section, as source text."""
    if isinstance(item, Prose):
        return item.source
    if isinstance(item, Block):
        return _write_block(item)
    if isinstance(item, Embed):
        return _write_embed(item)
    return _write_include(item)


def write_column(column: Column) -> str:
    """One column's declaration — what a typed header row (or a template body) carries for it."""
    if column.inherited:
        return column.name
    return f"{column.name}: {write_type(column.type_spec)}"


def write_metadata(meta: Metadata) -> list[str]:
    """A document's metadata block as source lines (``> key: value``, then its `@` annotations)."""
    lines: list[str] = []
    fields: tuple[tuple[str, object], ...] = (
        ("format", _written_format(meta.format)),
        ("version", meta.version),
        ("description", meta.description),
        ("source", meta.source),
        ("count", meta.count),
        ("schema", meta.schema_url),
        ("generated", meta.generated),
        ("required", meta.required),
        ("template", meta.template),
        ("theme", meta.theme),
        ("scheme", meta.scheme),
        ("layout", meta.layout),
    )
    for key, value in fields:
        if value is None:
            continue
        lines.append(f"> {key}: {_scalar_text(value)}")
    for key in sorted(meta.extra):
        lines.append(f"> {key}: {meta.extra[key]}")
    for annotation in meta.annotations:
        lines.append(f"> {write_annotation(annotation)}")
    return lines


def _written_format(declared: str | None) -> str | None:
    """The ``format`` value to write: the deprecated alias ``tmd`` is accepted, never emitted (§14.8)."""
    return DEPRECATED_FORMAT_REPLACEMENT if declared == DEPRECATED_FORMAT else declared


def _write_block(block: Block) -> str:
    lines = [f"```{block.type}"]
    lines.extend(f"{key}: {value}" for key, value in block.properties.items())
    lines.append("```")
    return "\n".join(lines)


def _write_include(include: Include) -> str:
    arguments = [include.ref]
    if include.only:
        arguments.append(f"only={INCLUDE_ONLY_SEPARATOR.join(include.only)}")
    if include.as_name is not None:
        arguments.append(f"as={include.as_name}")
    body = "\n".join(f"{key}: {value}" for key, value in include.binds.items())
    fence = fence_for(body)
    opener = f"{fence}{INCLUDE_ID}({', '.join(arguments)})"
    return f"{opener}\n{body}\n{fence}" if body else f"{opener}\n{fence}"


def _write_embed(embed: Embed) -> str:
    arguments = [embed.syntax]
    if embed.encoding != "text":
        arguments.append(f"encoding={embed.encoding}")
    if embed.compression != "none":
        arguments.append(f"compression={embed.compression}")
    fence = fence_for(embed.content)
    return f"{fence}embed({', '.join(arguments)})\n{embed.content}\n{fence}"


# ---------------------------------------------------------------------------
# Type expressions and annotations
# ---------------------------------------------------------------------------


def write_type(spec: TypeSpec) -> str:
    """Render a :class:`TypeSpec` back into a type expression."""
    if spec.embed is not None:
        arguments = [spec.embed.syntax]
        if spec.embed.encoding != "text":
            arguments.append(f"encoding={spec.embed.encoding}")
        if spec.embed.compression != "none":
            arguments.append(f"compression={spec.embed.compression}")
        text = f"embed({', '.join(arguments)})"
    elif spec.inline is not None:
        fields = ", ".join(f"{name}: {write_type(sub)}" for name, sub in spec.inline.items())
        text = "{" + fields + "}"
    else:
        text = spec.scalar.value if spec.scalar is not None else ScalarType.STR.value
    if spec.optional:
        text += "?"
    if spec.array:
        text += "[]"
    if spec.enum:
        # The separator pipe is escaped too: a type expression is written
        # inside a table row, where a bare ``|`` ends the cell (§4.2).
        text += " enum(" + r"\|".join(_escape_pipes(value) for value in spec.enum) + ")"
    if spec.default is not None:
        text += f" = {spec.default}"
    if spec.range is not None:
        low, high = spec.range
        text += f" [{low:g}..{high:g}]"
    if spec.regex is not None:
        text += f" [{spec.regex}]"
    if spec.description is not None:
        text += f' "{spec.description}"'
    if spec.fk is not None:
        text += f" -> {spec.fk[0]}.{spec.fk[1]}"
    for annotation in spec.annotations:
        text += " " + write_annotation(annotation)
    return text


def write_annotation(annotation: Annotation) -> str:
    """Render an annotation — quoting argument values that need it."""
    if not annotation.args:
        return f"@{annotation.concept}"
    rendered: list[str] = []
    for key, value in annotation.args.items():
        if value == "":
            rendered.append(key)
        elif _is_bare_argument(value):
            rendered.append(f"{key}={value}")
        else:
            escaped = value.replace("\\", "\\\\").replace('"', '\\"')
            rendered.append(f'{key}="{escaped}"')
    return f"@{annotation.concept}({', '.join(rendered)})"


def _is_bare_argument(value: str) -> bool:
    return bool(value) and not any(char.isspace() or char in ',()"' for char in value)


def _escape_pipes(value: str) -> str:
    return value.replace("\\", "\\\\").replace("|", "\\|")


# ---------------------------------------------------------------------------
# Cells
# ---------------------------------------------------------------------------


def write_cell(value: object, spec: TypeSpec) -> str:
    """One cell in its canonical source spelling (§9.1) — the form a reader would write.

    The declared type decides the form, not the Python value (``true`` for a bool, ``null`` for
    ``None``, the JSON text for a ``json`` column); validation compares a document's own literals
    against it (§10.1)."""
    if value is MISSING:
        return ""
    if value is None:
        return "null"
    if value is UNKNOWN:
        return "UNKNOWN"
    if value is NA:
        return "N/A"
    if isinstance(value, Embed):
        return _escape_cell(value.content)
    # The declared type decides the source form, not the Python value: an
    # inline object is `{field: value}` only when the column declares one,
    # an array is comma-separated only when the column declares `[]`, and a
    # `json` column holds arbitrary JSON — which must be written *as JSON*
    # or it could not be read back (§9.1, §9.2).
    if spec.array and isinstance(value, list):
        return _write_array(value, spec)
    if spec.inline is not None and isinstance(value, dict):
        return _write_inline_object(value, spec)
    if spec.scalar is ScalarType.JSON:
        return _escape_cell(json.dumps(value, default=str))
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return "nan" if value != value else repr(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return value.isoformat()
    if isinstance(value, _uuid.UUID):
        return str(value)
    if isinstance(value, str):
        return _write_string(value)
    return json.dumps(value, default=str)


def _write_string(value: str) -> str:
    """A string cell: quoted when anything about it is ambiguous, escaped otherwise.

    Quoting is the general form — it protects empty strings, padding,
    sentinel-looking text, edge quotes and newlines (written as the
    single-line ``\\n`` escape).  Everything else is escaped in place.
    """
    if value == "":
        return '""'
    ambiguous = (
        "\n" in value
        or value != value.strip()
        or value in _RESERVED_LITERALS
        or (value.startswith('"') and value.endswith('"'))
    )
    body = _escape_cell(value)
    return f'"{body}"' if ambiguous else body


def _escape_cell(value: str) -> str:
    for old, new in _ESCAPES:
        value = value.replace(old, new)
    return value


def _write_array(values: list[object], spec: TypeSpec) -> str:
    if not values:
        return "[]"
    element_spec = TypeSpec(
        scalar=spec.scalar,
        enum=spec.enum,
        default=None,
        range=spec.range,
        regex=spec.regex,
        inline=spec.inline,
        embed=spec.embed,
    )
    rendered: list[str] = []
    for element in values:
        text = write_cell(element, element_spec)
        # An element that starts with `{` or `[` protects its own commas —
        # the reader's element splitter is brace- and bracket-aware (§4.6).
        rendered.append(f'"{text}"' if "," in text and not text.startswith(('"', "{", "[")) else text)
    return ", ".join(rendered)


def _write_inline_object(value: dict[str, object], spec: TypeSpec) -> str:
    fields = spec.inline or {}
    parts: list[str] = []
    for key, item in value.items():
        field_spec = fields.get(key, TypeSpec(scalar=ScalarType.STR))
        parts.append(f"{key}: {write_cell(item, field_spec)}")
    return "{" + ", ".join(parts) + "}"


def _scalar_text(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


__all__ = ["write_annotation", "write_cell", "write_column", "write_document", "write_metadata", "write_type"]
