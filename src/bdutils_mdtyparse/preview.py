"""The preview contract: the addressable nodes of a rendered document and the text it says (SPEC §10.16).

An editor does not re-render a whole page on every keystroke: it holds the nodes it already has and asks what
changed. That needs two things this module owns, and neither depends on the *render options*:

* :func:`nodes` — every addressable node in document order: each **section** (its id, the hash of its canonical
  text, its source span) and each **prose run** inside it (the heading, paragraph, list, quote, fence, table or
  figure an author edits). A node's ``id`` is what ``data-mdty-node`` carries in the rendered HTML, so a client
  patches the element bearing that attribute; a node with no id of its own is addressed by its content hash.
* :func:`node_html` — one node rendered on its own: exactly what a patch entry carries, byte-identical to that
  element of a full render.

:func:`text` is the plain text of a document (a copy, a summary, an accessible fallback): the prose flattened
through the one Markdown engine, each table as tab-separated lines, section names on their own line.

A block or an embed is deliberately NOT a node — its renderer owns its markup and it has no independent editing
surface, so a change inside one changes its section's hash and the client patches the section.
"""

import hashlib
from dataclasses import dataclass, replace

from .language.models import Dataset, Document
from .language.prose import Prose
from .language.writer import write_dataset
from .plugins.base import ConvertOptions
from .plugins.std import html_render
from .plugins.std.prose_html import SECTION_HEADING_OFFSET, node_text, render_node

__all__ = ["PreviewNode", "node_html", "nodes", "text"]

#: The type of a section node (every other type is the prose node's own kind).
SECTION_TYPE = "section"

#: How much of a content hash an anonymous node's address carries (the same 16 hex ``data-mdty-node`` shows).
HASH_CHARS = 16


@dataclass(frozen=True, slots=True)
class PreviewNode:
    """One addressable node: what it is, what it holds now, and where it sits in the source."""

    id: str
    """The node's address — the value of its ``data-mdty-node`` attribute (an id, or a content hash)."""
    hash: str
    """Content hash of the node's canonical text: equal hashes are the same content, whatever the options."""
    type: str
    """``section``, or the prose node's kind (``heading``, ``paragraph``, ``list``, ``quote``, ``code``, ``table``,
    ``figure``, ``rule``)."""
    line: int
    end_line: int


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:HASH_CHARS]


def _prose_nodes(prose: Prose) -> list[PreviewNode]:
    return [
        PreviewNode(
            id=node.id or node.hash,
            hash=node.hash,
            type=str(node.kind),
            line=node.line,
            end_line=node.end_line,
        )
        for node in prose.nodes
    ]


def _own_text(ds: Dataset) -> str:
    """A section's canonical text *without* its prose runs.

    Each prose run is a node of its own, so the section's hash must cover only what the section itself owns — its
    name, its lead-in, its table, its blocks and embeds. Editing one paragraph then patches exactly that paragraph,
    not its whole section.
    """
    return write_dataset(replace(ds, items=[item for item in ds.items if not isinstance(item, Prose)]))


def nodes(document: Document) -> tuple[PreviewNode, ...]:
    """Every addressable node of *document*, in document order (sections and the prose runs they hold)."""
    out: list[PreviewNode] = []
    for prose in document.preamble:
        out.extend(_prose_nodes(prose))
    for ds in document.datasets:
        source = _own_text(ds)
        out.append(
            PreviewNode(
                id=ds.id or _content_hash(source),
                hash=_content_hash(source),
                type=SECTION_TYPE,
                line=ds.line,
                end_line=ds.end_line,
            )
        )
        for prose in ds.prose:
            out.extend(_prose_nodes(prose))
    return tuple(out)


def node_html(document: Document, node_id: str, *, options: ConvertOptions | None = None) -> str | None:
    """The HTML of the node addressed *node_id* — the body of a patch entry — or ``None`` for an unknown address."""
    opts = options or ConvertOptions()
    for prose in document.preamble:
        if (found := _prose_node_html(prose, node_id)) is not None:
            return found
    for ds in document.datasets:
        if (ds.id or "") == node_id:
            return html_render.render_section(ds, opts)
        for prose in ds.prose:
            if (found := _prose_node_html(prose, node_id)) is not None:
                return found
    return None


def _prose_node_html(prose: Prose, node_id: str) -> str | None:
    for node in prose.nodes:
        if (node.id or node.hash) == node_id:
            return render_node(node, heading_offset=SECTION_HEADING_OFFSET)
    return None


def text(document: Document) -> str:
    """The document as plain text: section names, prose and tables, without markup."""
    blocks: list[str] = [_prose_text(prose) for prose in document.preamble]
    for ds in document.datasets:
        lines = [ds.name, "; ".join(ds.description)]
        lines.extend(_prose_text(prose) for prose in ds.prose)
        lines.extend(_table_lines(ds))
        blocks.append("\n".join(line for line in lines if line.strip()))
    return "\n\n".join(block for block in blocks if block.strip()) + "\n"


def _prose_text(prose: Prose) -> str:
    """One prose run as text — one line per node (a heading, a paragraph, a fence), blank ones dropped."""
    return "\n".join(node_text(node) for node in prose.nodes if node_text(node).strip())


def _table_lines(ds: Dataset) -> list[str]:
    """A section's table as tab-separated lines (its labels, then its display cells) — text a reader can copy."""
    if not ds.columns:
        return []
    rows = ["\t".join(col.label for col in ds.columns)]
    rows.extend(
        "\t".join(html_render.cell_text(col, value) for col, value in zip(ds.columns, row, strict=True))
        for row in ds.rows
    )
    return rows
