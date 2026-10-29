"""Prose as HTML — the renderer for the Markdown a document keeps between its structure (SPEC §2.5).

Every node of the prose index becomes one element, and the element comes from the platform's **one** Markdown
implementation (:mod:`bdutils_mdtyparse.prose`): the engine decides how a heading, paragraph, list, quote, fence,
table or rule looks, and this module adds what only the document layer knows — ``data-mdty-node`` (the node's
content hash) and, when the source position is known, ``data-mdty-lines`` (``first-last``), so a preview can map
a click back to the text and diff two renders node by node.  A heading's ``id`` (its anchor) becomes the
element's ``id``.  The engine is asked for the *document* policy: images degrade to their alt text (prose never
fetches or inlines one), raw HTML is escaped, and a link renders as an anchor only for an allowed scheme.

A **figure** stays here: a standalone image line is not an inline image, it is a labelled placeholder
(``figure.figure-placeholder``) naming the target and its caption — the document layer's own judgement, and the
one node whose markup is not Markdown's.  That is also why this module is small now: it is the node contract,
not a second renderer.
"""

import re

from ...language.prose import Prose, ProseKind, ProseNode, figure_parts
from ...prose import ProseOptions, to_html
from ...prose.dom import Attr, Tag, element, serialize, text_content

#: A prose ``##`` heading inside a section (whose name is an ``h2``) is an ``h3``.
SECTION_HEADING_OFFSET = 1

#: The node contract's own attributes — the document layer's, not the engine's.
_NODE_ATTR = "data-mdty-node"
_LINES_ATTR = "data-mdty-lines"

#: A heading's anchor suffix (`## Title {#anchor}`) is the document layer's convention, not Markdown's: the
#: engine renders the title, the node supplies the id (``node.id``).
_ANCHOR_SUFFIX_RE = re.compile(r"[ \t]*\{#[^\s}]+\}[ \t]*$")

#: The prose stylesheet — tokens only, like the rest of the page (``var(--mdty-*)``).
PROSE_CSS = """
.prose{margin:.5rem 0 1rem;line-height:1.55}
.prose p{margin:.5rem 0}
.prose blockquote{margin:.6rem 0;padding:.1rem 0 .1rem .8rem;border-left:3px solid var(--mdty-border);
                  color:var(--mdty-muted)}
.prose pre{background:var(--mdty-code);border:1px solid var(--mdty-border);border-radius:4px;
           padding:.5rem .6rem;overflow:auto;font-size:.85rem}
.prose code{font-size:.9em}
.prose hr{border:0;border-top:1px solid var(--mdty-border);margin:1rem 0}
.prose table{margin:.6rem 0}
.prose th,.prose td{white-space:normal;text-align:left;height:auto;padding:.3rem .5rem}
.prose figure.figure-placeholder{margin:.6rem 0;padding:.5rem .6rem;border:1px dashed var(--mdty-border);
                                 color:var(--mdty-muted);font-size:.85rem}
""".strip()


def render_prose(prose: Prose, *, heading_offset: int = 0) -> str:
    """The HTML of one prose run, one element per node (in a wrapper ``div`` the stylesheet targets)."""
    body = "\n".join(render_node(node, heading_offset=heading_offset) for node in prose.nodes)
    return f'<div class="prose">\n{body}\n</div>' if body else ""


def render_node(node: ProseNode, *, heading_offset: int = 0) -> str:
    """One prose node as one HTML element (the engine renders it; the node's attributes go on it)."""
    if node.kind is ProseKind.FIGURE:
        return _figure(node)
    source = _ANCHOR_SUFFIX_RE.sub("", node.text) if node.kind is ProseKind.HEADING else node.text
    fragment = to_html(source, options=ProseOptions(heading_offset=heading_offset))
    elements = [*fragment.elements]
    if not elements:
        return ""
    # The engine renders a node's markdown; the node's identity is what makes the result addressable.
    elements[0].attrs.update(_node_attrs(node))
    return serialize(elements)


def _node_attrs(node: ProseNode) -> dict[str, str]:
    """The node contract: its address (its id when it has one, else its content hash), its line span and its anchor id.

    ``data-mdty-node`` is what a preview patches by — one address per node, so an element can be replaced in place.
    """
    attrs = {_NODE_ATTR: node.id or node.hash}
    if node.line:
        attrs[_LINES_ATTR] = f"{node.line}-{node.end_line}"
    if node.id:
        attrs[Attr.ID] = node.id
    return attrs


def node_text(node: ProseNode) -> str:
    """The plain text of one prose node — its Markdown flattened, a heading's ``{#anchor}`` suffix stripped.

    The document layer's own rule (the anchor is an id, not prose), which is why it lives here beside
    :func:`render_node` and not in the Markdown engine.
    """
    source = _ANCHOR_SUFFIX_RE.sub("", node.text) if node.kind is ProseKind.HEADING else node.text
    return text_content(to_html(source, options=ProseOptions()).elements)


def _figure(node: ProseNode) -> str:
    """A figure as a labelled placeholder — prose never inlines an image (the document's own rule)."""
    alt, _target, caption = figure_parts(node)
    label = alt or "figure"
    tail = f" \u2014 {caption}" if caption else ""
    return serialize(
        [
            element(
                Tag.FIGURE,
                [element(Tag.FIGCAPTION, [f"{label}{tail}"])],
                **{Attr.CLASS: "figure-placeholder", **_node_attrs(node)},
            )
        ]
    )


__all__ = ["PROSE_CSS", "SECTION_HEADING_OFFSET", "node_text", "render_node", "render_prose"]
