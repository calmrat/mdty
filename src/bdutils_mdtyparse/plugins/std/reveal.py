"""Reveal plugin — the deck target (§10.9).

A document becomes a **slide deck**: datasets without a ``slides`` block
render as one overview slide each (the table, exactly as the page shows it),
and a dataset carrying a ``slides`` block renders one slide per **row** —
``title``, ``body``, optional speaker ``notes`` and a ``fragment`` step.

The deck is themed by the same resource system as the page (§10.7): the
active theme's colour tokens are written into reveal.js' own custom
properties, so ``> theme: contrast`` restyles the deck too.

reveal.js is loaded from a CDN — the deck is a *page*, not an archive; the
``reveal`` syntax declares what it is, and the converter writes it.
"""

import html as _html
from collections.abc import Mapping

from ...exceptions import MdtyConversionError
from ...language.models import Block, Dataset, Document
from ...language.richtext import to_html as rich_html
from ...protocol import Support
from ...vocabulary.catalog import SLIDES_PROPERTIES
from ..base import BlockType, ConvertOptions, PluginInfo, SimplePlugin, Syntax, SyntaxKind
from . import html_render
from .theme import DEFAULT_THEME

#: reveal.js (MIT) — the runtime and its base stylesheet, both pinned and
#: integrity-checked (hashes of the two ``dist/`` files below).
REVEAL_CDN = "https://unpkg.com/reveal.js@5.1.0"
REVEAL_RUNTIME_INTEGRITY = "sha384-M/JtqCVlLcK9lwVnBnMXP0V577CBULkjodKsR/PITOe4MSKNbbwqCemEyluOw0+5"
REVEAL_STYLE_INTEGRITY = "sha384-YgvgKeZJykuztG+iQPoZHNZENTFZvOcOJ/uRzmJTje6GHYN9zAw+y5rx/L8MQKA/"

#: Which colour token feeds which reveal variable — the mapping *is* the theme
#: integration: reveal styles itself from the same palette the page uses.
REVEAL_VARIABLES: tuple[tuple[str, str], ...] = (
    ("bg", "--r-background-color"),
    ("text", "--r-main-color"),
    ("text", "--r-heading-color"),
    ("accent", "--r-link-color"),
    ("accent", "--r-selection-background-color"),
    ("accent-text", "--r-selection-color"),
)


def render_reveal(document: Document, options: ConvertOptions) -> str:
    """Render *document* as a standalone reveal.js deck.

    The deck loads its runtime and stylesheet from a CDN (§10.9), which an untrusted render may
    never do (§15.2), so that combination is refused rather than quietly degraded.
    """
    if options.untrusted:
        raise MdtyConversionError(
            "the reveal target loads a remote runtime and cannot render an untrusted document"
        )
    title = html_render.document_title(document, options)
    slides = [slide for ds in document.datasets for slide in _slides(ds, options)]
    if not slides:
        slides = ["<section><h2>Empty document</h2></section>"]
    body = "\n".join(slides)
    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            f"<title>{_esc(title)}</title>",
            f'<link rel="icon" href="{html_render.FAVICON}">',
            f'<link rel="stylesheet" href="{REVEAL_CDN}/dist/reveal.css" '
            f'integrity="{REVEAL_STYLE_INTEGRITY}" crossorigin="anonymous">',
            f"<style>\n{_deck_css(options)}</style>",
            "</head>",
            "<body>",
            '<div class="reveal"><div class="slides">',
            body,
            "</div></div>",
            f'<script src="{REVEAL_CDN}/dist/reveal.js" '
            f'integrity="{REVEAL_RUNTIME_INTEGRITY}" '
            'crossorigin="anonymous"></script>',
            "<script>Reveal.initialize({hash: true, slideNumber: true});</script>",
            "</body>",
            "</html>",
            "",
        ]
    )


def _slides(ds: Dataset, options: ConvertOptions) -> list[str]:
    """The slides a dataset contributes: its rows, or one overview slide."""
    block = next((b for b in ds.blocks if b.type == "slides"), None)
    if block is None:
        return [
            '<section class="overview">'
            f"<h2>{_esc(ds.name)}</h2>{html_render.render_dataset_body(ds, options)}</section>"
        ]
    return _rows_to_slides(ds, block, options)


def _rows_to_slides(ds: Dataset, block: Block, options: ConvertOptions) -> list[str]:
    title_idx = ds.column_index(block.properties.get("title", ""))
    if title_idx is None:
        raise MdtyConversionError(f"{ds.name}: slides block requires title=<column>")
    body_idx = ds.column_index(block.properties["body"]) if "body" in block.properties else None
    notes_idx = ds.column_index(block.properties["notes"]) if "notes" in block.properties else None
    fragment_idx = ds.column_index(block.properties["fragment"]) if "fragment" in block.properties else None

    slides: list[str] = []
    for row in ds.rows:
        title = html_render.render_cell(row[title_idx], ds.columns[title_idx], options)
        parts = [f"<h2>{title}</h2>"]
        if body_idx is not None:
            body = html_render.render_cell(row[body_idx], ds.columns[body_idx], options)
            if body:
                step = fragment_idx is not None and bool(row[fragment_idx])
                parts.append(f'<div class="fragment">{body}</div>' if step else f"<div>{body}</div>")
        if notes_idx is not None and row[notes_idx] is not None and not _empty(row[notes_idx]):
            parts.append(f'<aside class="notes">{rich_html(str(row[notes_idx]))}</aside>')
        slides.append("<section>" + "".join(parts) + "</section>")
    return slides


def _empty(value: object) -> bool:
    return isinstance(value, str) and not value.strip()


def _deck_css(options: ConvertOptions) -> str:
    """The theme's tokens as reveal custom properties (plus scheme handling)."""
    theme = (options.resources.theme(options.theme) if options.resources else None) or DEFAULT_THEME
    requested = options.scheme if options.scheme in ("light", "dark") else "light"
    active = theme.scheme(requested)
    lines = [":root{" + _reveal_block(active.tokens) + "}"]
    if options.scheme == "auto" and theme.dark is not None:
        lines.append("@media (prefers-color-scheme: dark){:root{" + _reveal_block(theme.dark.tokens) + "}}")
    lines.append(
        ".reveal .slides section{text-align:left}"
        ".reveal h1,.reveal h2,.reveal h3{text-transform:none}"
        ".reveal table{font-size:.6em;width:100%}"
        ".reveal table th,.reveal table td{padding:0 .3em}"
    )
    return "\n".join(lines) + "\n"


def _reveal_block(tokens: Mapping[str, str]) -> str:
    return "".join(f"{variable}:{tokens.get(token, '')};" for token, variable in REVEAL_VARIABLES)


def _esc(value: object) -> str:
    return _html.escape(str(value))


SLIDES_BLOCK = BlockType(
    id="slides",
    title="Slides",
    summary="One slide per row: title, body, speaker notes, optional fragment step.",
    dsl="title (required), body, notes, fragment — every property names a column",
    properties=SLIDES_PROPERTIES,
)

PLUGIN = SimplePlugin(
    info=PluginInfo(
        id="mdty.reveal",
        title="Slide decks",
        summary="Renders documents as reveal.js decks, themed by the active theme.",
        support=Support("1.0"),
    ),
    syntaxes=(
        Syntax(
            "reveal",
            "application/x-mdty-reveal",
            SyntaxKind.DOCUMENT,
            (".reveal.html",),
            "A reveal.js slide deck — one slide per row of a `slides` dataset.",
            "standalone HTML: reveal.js runtime from a CDN, theme tokens as --r-* variables",
        ),
    ),
    blocks=(SLIDES_BLOCK,),
    converters={"reveal": render_reveal},
)


__all__ = [
    "PLUGIN",
    "REVEAL_CDN",
    "REVEAL_RUNTIME_INTEGRITY",
    "REVEAL_STYLE_INTEGRITY",
    "SLIDES_BLOCK",
    "render_reveal",
]
