"""Markdown plugin — normalised Markdown for downstream document tooling.

This is the **docsparse hand-off**: a ``.mdty`` file keeps its schema inline
(``| id: int |``), which is right for prompts and parsers but wrong for a
renderer.  ``mdty convert --to md`` emits clean Markdown — type annotations
stripped, ``@ui.check`` booleans as ``\u2713``/blank, sentinels as empty cells,
rich-text cells passed through — which ``docsparse convert to-pdf`` and
friends can consume unchanged.  ``--keep-types`` writes the typed header row
instead of the labels (``write_column``), so the Markdown re-parses to the same
columns: types, ranges, enums, labels and annotations survive the trip.  Embedded content (§10.5) becomes a fenced
block of its own syntax (docsparse renders ``mermaid`` diagrams) or a data-URI
image for binary payloads.
"""

import base64

from ...exceptions import MdtyError
from ...language.embeds import Embed
from ...language.models import Column, Dataset, Document, Item
from ...language.prose import Prose
from ...language.richtext import to_plain
from ...language.sentinels import MISSING, NA, UNKNOWN
from ...language.writer import write_cell, write_column, write_metadata
from ...protocol import Support
from ..base import ConvertOptions, PluginInfo, SimplePlugin, Syntax, SyntaxKind

#: Cells whose value is a sentinel (no information) render as empty.
_EMPTY = (MISSING, UNKNOWN, NA)


def _to_md(document: Document, options: ConvertOptions) -> str:
    """Markdown for downstream tooling — see :func:`to_markdown`."""
    if options.keep_types:
        return _to_md_schema(document, options)
    sections = [text for ds in document.datasets if (text := _dataset_to_md(ds, options))]
    return "\n\n".join(sections) + "\n"


def _to_md_schema(document: Document, options: ConvertOptions) -> str:
    """The schema-bearing Markdown (:data:`ConvertOptions.keep_types`): declarations written as mdty writes them.

    Metadata, section names, typed header rows and cells come from the canonical writer
    (:func:`write_metadata`, :func:`write_column`, :func:`write_cell`), so the file re-parses to the same
    datasets — types, ranges, enums, labels, annotations and rows survive. It is still the md target, though:
    embeds render as fenced blocks or data-URI images, and blocks, templates, includes and comments are not
    carried (the md target never carried them).
    """
    chunks: list[str] = []
    if document.metadata is not None:
        metadata = write_metadata(document.metadata)
        if metadata:
            chunks.append("\n".join(metadata))
    for ds in document.datasets:
        section = [f"# {ds.name}"]
        if ds.description:
            section.append("")
            section.extend(f"- {line}" for line in ds.description)
        if ds.columns:
            section.append("")
            section.append("| " + " | ".join(write_column(col) for col in ds.columns) + " |")
            section.append("|" + "|".join("---" for _ in ds.columns) + "|")
            for row in ds.rows:
                cells = [write_cell(value, col.type_spec) for value, col in zip(row, ds.columns, strict=True)]
                section.append("| " + " | ".join(cells) + " |")
        section.extend(f"\n{_embed_md(embed, options)}" for embed in ds.embeds)
        chunks.append("\n".join(section))
    return "\n\n".join(chunks) + "\n"


#: Public name — docsparse's plugin (and any other target) composes the
#: hand-off renderer instead of duplicating it.
to_markdown = _to_md


def _dataset_to_md(ds: Dataset, options: ConvertOptions) -> str:
    """One section: its heading, lead-in, prose and embeds in document order, around its table.

    A section without a table (prose or fenced-only) writes no header row and no separator row — an empty
    ``|  |`` row is not a table, it is noise. Blocks and includes have no Markdown spelling and are not carried
    (§9.2); prose is written exactly as it was read, so the hand-off holds every paragraph an author wrote.
    """
    parts: list[str] = [f"# {ds.name}"]
    if ds.description:
        parts.append("\n".join(f"- {line}" for line in ds.description))
    lead = (
        [f"*Source: {to_plain(ds.metadata.source)}*"]
        if ds.metadata is not None and ds.metadata.source
        else []
    )
    if lead:
        parts.append("\n".join(lead))
    content = ds.content()
    parts.extend(_items_md(content.before_table, options))
    if ds.columns:
        parts.append(_table_md(ds, options))
    parts.extend(_items_md(content.after_table, options))
    return "\n\n".join(part for part in parts if part)


def _items_md(items: tuple[Item, ...], options: ConvertOptions) -> list[str]:
    """The Markdown of a section's content items: prose verbatim, an embed as a fence or a data URI."""
    out: list[str] = []
    for item in items:
        if isinstance(item, Prose):
            out.append(item.source)
        elif isinstance(item, Embed):
            out.append(_embed_md(item, options))
    return out


def _table_md(ds: Dataset, options: ConvertOptions) -> str:
    """The section's table: column labels (the renderer hand-off) or declarations (``keep_types``), checks as glyphs."""
    check_cols = {i for i, col in enumerate(ds.columns) if col.annotation("ui.check") is not None}
    head = (
        [write_column(col) for col in ds.columns] if options.keep_types else [col.label for col in ds.columns]
    )
    table = ["| " + " | ".join(head) + " |", "|" + "|".join(["---"] * len(ds.columns)) + "|"]
    for row in ds.rows:
        cells = [
            _cell_md(value, col, is_check=i in check_cols, options=options)
            for i, (value, col) in enumerate(zip(row, ds.columns, strict=True))
        ]
        table.append("| " + " | ".join(cells) + " |")
    return "\n".join(table)


def _embed_md(embed: Embed, options: ConvertOptions) -> str:
    syntax = options.resolve_syntax(embed.syntax) if options.resolve_syntax else None
    mime = syntax.mime if syntax is not None else ""
    try:
        if mime.startswith("image/"):
            data = base64.b64encode(embed.to_bytes()).decode("ascii")
            return f"![{embed.syntax} embed](data:{mime};base64,{data})"
        text = embed.to_text()
    except MdtyError as exc:
        return f"<!-- embedded {embed.syntax} could not be decoded: {exc} -->"
    fence = "`" * max(3, _longest_backtick_run(text) + 1)
    return f"{fence}{embed.syntax}\n{text}\n{fence}"


def _longest_backtick_run(text: str) -> int:
    longest = 0
    run = 0
    for ch in text:
        run = run + 1 if ch == "`" else 0
        longest = max(longest, run)
    return longest


def _cell_md(value: object, column: Column, *, is_check: bool, options: ConvertOptions) -> str:
    if value is None or value in _EMPTY:
        return ""
    if isinstance(value, Embed):
        return _flatten(_embed_md(value, options).replace("\n", " "))
    if isinstance(value, bool):
        if not is_check:
            return "true" if value else "false"
        check = column.annotation("ui.check")
        glyph = (check.arg("glyph") if check else None) or "\u2713"
        return glyph if value else ""
    if isinstance(value, (dict, list)):
        return _flatten(_nested_text(value))
    # Rich text is native Markdown — pass it through, markers and all (§3.5); a newline would break the row.
    return _flatten(str(value))


def _nested_text(value: object) -> str:
    """A nested value as ``key: value`` pairs — JSON is not a readable cell.

    The same rule as the html target (§3.3), in plain text: an inline object
    becomes its pairs, an array of them becomes a parenthesised list, and a
    scalar keeps the cell formatting it would have had on its own.
    """
    if isinstance(value, dict):
        return ", ".join(f"{key}: {_nested_text(item)}" for key, item in value.items())
    if isinstance(value, list):
        return "(" + ", ".join(_nested_group(item) for item in value) + ")"
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None or value in _EMPTY:
        return ""
    return to_plain(str(value))


def _nested_group(value: object) -> str:
    """One element inside an array — braced when it is an object itself.

    Without the braces `(lat: 52.5, lon: 13.4, lat: 48.1, lon: 11.6)` reads as
    one four-field object instead of two two-field ones; the braces are also
    what the source syntax would have used.
    """
    if isinstance(value, dict):
        return "{" + _nested_text(value) + "}"
    return _nested_text(value)


def _flatten(text: str) -> str:
    """Single-line cell text: cell separators and newlines cannot survive a row."""
    return text.replace("\n", " ").replace("|", "\\|")


PLUGIN = SimplePlugin(
    info=PluginInfo(
        id="mdty.markdown",
        title="Markdown (docsparse hand-off)",
        summary="Clean Markdown output — type annotations stripped, presentation cells rendered.",
        support=Support("1.0"),
    ),
    syntaxes=(
        Syntax(
            "md",
            "text/markdown",
            SyntaxKind.MARKUP,
            (".md", ".markdown"),
            "Markdown — plain tables, ready for docsparse pipelines.",
            "pipe tables with a header and separator row",
        ),
    ),
    converters={"md": _to_md},
)


__all__ = ["PLUGIN", "to_markdown"]
