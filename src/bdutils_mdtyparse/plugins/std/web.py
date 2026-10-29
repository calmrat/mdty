"""Web plugin — web concept packs, the ``html`` syntax and the built-in blocks.

Blocks are where "everything is a plugin" pays off for writers: the
``timeline``, ``cards`` and ``panes`` components are declared here with
their property DSLs and their renderers, and any converter can compose them
through ``options.render_block`` without knowing what a timeline is.

The ``html`` target is **htmx-native by default** (§10.8): the page loads the
htmx runtime, boosts navigation and gives server-backed components their
``hx-*`` wiring — ``--no-htmx`` turns it all off.
"""

from ...language.models import Block, Dataset, Document
from ...protocol import Support
from ...vocabulary.catalog import (
    CARDS_PROPERTIES,
    CSS_CONCEPTS,
    HTML_CONCEPTS,
    PANES_PROPERTIES,
    TIMELINE_PROPERTIES,
    UI_CONCEPTS,
    UX_CONCEPTS,
)
from ..base import BlockType, ConvertOptions, PluginInfo, SimplePlugin, Syntax, SyntaxKind
from . import html_render


def _to_html(document: Document, options: ConvertOptions) -> str:
    return html_render.render_html(document, options)


def _render_timeline(block: Block, dataset: Dataset, options: ConvertOptions) -> str | None:
    return html_render.render_timeline_block(block, dataset, options)


def _render_cards(block: Block, dataset: Dataset, options: ConvertOptions) -> str | None:
    return html_render.render_cards_block(block, dataset, options)


def _render_panes(block: Block, dataset: Dataset, options: ConvertOptions) -> str | None:
    return html_render.render_panes_block(block, dataset, options)


TIMELINE_BLOCK = BlockType(
    id="timeline",
    title="Timeline",
    summary="A lane-per-feature chart: one marker per change, hover for detail.",
    dsl="x (required), marker, lanes — every property names a column of the dataset",
    properties=TIMELINE_PROPERTIES,
    renderers={"html": _render_timeline},
)

CARDS_BLOCK = BlockType(
    id="cards",
    title="Cards",
    summary="A responsive grid of cards — one per row, optionally linked and illustrated.",
    dsl="title (required), body, media, icon, href, heading, columns — columns/heading are literals",
    properties=CARDS_PROPERTIES,
    renderers={"html": _render_cards},
)

PANES_BLOCK = BlockType(
    id="panes",
    title="Panes",
    summary="Exclusive disclosure panes; a `src` column makes each pane load on demand over htmx.",
    dsl="title (required), body, icon, src, heading — body/src name columns",
    properties=PANES_PROPERTIES,
    renderers={"html": _render_panes},
)

PLUGIN = SimplePlugin(
    info=PluginInfo(
        id="mdty.web",
        title="Web rendering",
        summary="HTML/CSS/UI/UX concepts, the html syntax and the timeline/cards/panes blocks.",
        # The renderer implements one exact revision of the web concept set,
        # so it pins rather than floats — the registry refuses it on any
        # other protocol version instead of rendering it subtly wrong.
        support=Support("1.0", pinned="1.1.0"),
    ),
    concepts=HTML_CONCEPTS + CSS_CONCEPTS + UI_CONCEPTS + UX_CONCEPTS,
    syntaxes=(
        Syntax(
            "html",
            "text/html",
            SyntaxKind.MARKUP,
            (".html", ".htm"),
            "A standalone web page — semantic HTML plus an inline stylesheet.",
            "semantic HTML + theme CSS custom properties; htmx-native by default (§10.8)",
        ),
    ),
    blocks=(TIMELINE_BLOCK, CARDS_BLOCK, PANES_BLOCK),
    converters={"html": _to_html},
)


__all__ = ["CARDS_BLOCK", "PANES_BLOCK", "PLUGIN", "TIMELINE_BLOCK"]
