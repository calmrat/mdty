"""HTML renderer — implements the web concept pack (``html.*``, ``css.*``, ``ui.*``, ``ux.*``).

Design rules the code below enforces:

* **No script** (``ux.zero-script``): disclosure is ``<details>``/``<summary>``,
  hover text is the native ``title`` attribute.
* **Union rollup** (``ux.rollup-union``): a grouped table row shows the union
  of its members, so aggregation never hides a change.
* **Quiet empties** (``ux.empty-state``): groups with no members still render,
  muted, when the group column declares a bounded range.
* **Deterministic order** (``ux.deterministic-order``): groups, lanes and
  legends are sorted; two renders of the same document are identical.
* Everything that reaches the output is escaped — text via
  :func:`bdutils_mdtyparse.richtext.to_html`, attributes via
  :func:`html.escape`.  Annotation values that end up in CSS (``css.color``)
  are validated against a strict colour grammar first.
"""

import base64
import html as _html
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from urllib.parse import quote

from bdutils_corezero.media_types import RASTER_WEB_MIMES, ImageMime
from bdutils_identityzero.normalize import slug_key

from ...exceptions import MdtyConversionError, MdtyError
from ...language.embeds import Embed
from ...language.limits import Limit
from ...language.models import Block, Column, Dataset, Document, Include, Item
from ...language.prose import Prose
from ...language.richtext import to_html as rich_html
from ...language.richtext import to_plain
from ...language.sentinels import MISSING, NA, UNKNOWN
from ...language.types import ScalarType
from ...vocabulary.resources import COLOR_TOKENS, DEFAULT_LAYOUT_ID, Avatar, AvatarRequest, Emoji, Icon
from ..base import ConvertOptions, Syntax, SyntaxKind
from .prose_html import PROSE_CSS, SECTION_HEADING_OFFSET, render_prose
from .theme import DEFAULT_THEME, LAYOUTS

#: A multi-column layout has at least this many columns...
_COLUMNS_MIN = 1
#: ...and at most this many.
_COLUMNS_MAX = 6
#: An avatar is at least this many pixels...
_AVATAR_SIZE_MIN = 8
#: ...and at most this many.
_AVATAR_SIZE_MAX = 256
#: HTML has headings h1 to h6.
_HEADING_LEVEL_MAX = 6

# ── Renderer constants (named — no magic numbers in the layout code) ────────

#: What an untrusted standalone page may load: nothing but its own inline styles and data-URI media
#: (SPEC §15.2) — no script, no connection, no frame, no form, no base.
UNTRUSTED_CSP = (
    "default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:; "
    "base-uri 'none'; form-action 'none'"
)

#: Raster MIME types an untrusted render may inline as a data-URI image (svg goes through ``<img>``
#: as ``image/svg+xml``, which cannot run script, and is handled by name).
UNTRUSTED_RASTER_MIMES = RASTER_WEB_MIMES
SVG_MIME = ImageMime.SVG
#: Embed syntaxes the trusted render inlines verbatim — the ones an untrusted render never does.
INLINE_SYNTAXES = frozenset({"svg", "html"})

_GLYPH_DEFAULT = "\u2713"
_LANE_HEIGHT = 34
_CHART_WIDTH = 760
_LABEL_GUTTER = 76
_TICK_GUTTER = 14
_MARKER_RADIUS = 6.5
_MARKER_SPACING = 13
_UNION_SEPARATOR = " \u00b7 "  # " · " — the page's union-cell separator

#: The page renders *through* the theme: every colour in the stylesheet is a
#: token reference, so a different theme restyles the whole document (§10.7).
_ACCENT = "var(--mdty-accent)"
_TONES = {"accent": _ACCENT, "positive": "var(--mdty-positive)", "muted": "var(--mdty-muted)"}
_TOKEN_VARS = {token: f"var(--mdty-{token})" for token in COLOR_TOKENS}

#: The htmx runtime (MIT) — the html target is htmx-native by default: servers
#: swap fragments in, and components with server-backed properties wire up.
#: Pinned to the stable 2.x line (htmx 4.0 is published but deliberately kept
#: off the npm ``latest`` tag, so 2.x is what browsers are meant to run) and
#: loaded with subresource integrity.
HTMX_CDN = "https://cdn.jsdelivr.net/npm/htmx.org@2.0.10/dist/htmx.min.js"
HTMX_INTEGRITY = "sha384-H5SrcfygHmAuTDZphMHqBJLc3FhssKjG7w/CeCpFReSfwBWDTKpkzPP8c+cLsK+V"

#: The page icon: a typed-row motif, inlined as a data URI so a standalone page
#: fetches nothing but the runtime (and never probes for ``/favicon.ico``).
#: Deliberately theme-independent — an icon is not part of the palette.
FAVICON = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' "
    "viewBox='0 0 16 16'%3E%3Crect width='16' height='16' rx='3' "
    "fill='%230f172a'/%3E%3Cpath d='M4 4.5h8M4 8h8M4 11.5h5' stroke='%2338bdf8' "
    "stroke-width='1.5' stroke-linecap='round'/%3E%3C/svg%3E"
)

#: The css baseline the html target emits for — **Baseline 2024**: every
#: feature the stylesheet and markup use is *widely available* in the
#: evergreen engines as of 2024 (Chrome/Edge 111+, Safari 16.4+, Firefox 121+),
#: so a page needs no polyfill and no vendor prefix.  That covers CSS nesting,
#: ``:has()``, custom properties, ``color-scheme``, ``::selection``,
#: ``<details name=…>`` and ``prefers-color-scheme``.  Nothing newer is used;
#: nothing older is emulated.
CSS_BASELINE = "baseline-2024"

#: Default number of columns in a ``cards`` grid (``columns:`` overrides it).
_CARD_COLUMNS = 3

#: How an inlined data-URI image starts — counted against the render's image limit.
_DATA_IMAGE_MARK = 'src="data:image/'
_SAFE_CSS_COLOR = re.compile(r"^(#[0-9a-fA-F]{3,8}|[a-zA-Z]{3,20})$")

_EMPTY = (MISSING, UNKNOWN, NA)


@dataclass(frozen=True, slots=True)
class _TableSpec:
    """Resolved ``@ui.table`` + ``@ui.badge`` + ``@ui.details`` dataset annotations."""

    group: str
    rollup: str
    badge: bool
    summary: str | None
    body: str | None


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def render_html(document: Document, options: ConvertOptions) -> str:
    """Render *document* as a standalone HTML page (or a fragment).

    Datasets render as tables (``@ui.table`` groups them); each dataset's
    blocks render after its table through ``options.render_block`` — the
    registry-injected dispatcher — so a converter composes block types it
    does not own.  The page carries the active theme as CSS custom
    properties (§10.7) and, by default, the htmx runtime (§10.8).
    """
    title = _document_title(document, options)
    body = [render_prose(prose) for prose in document.preamble]
    body.extend(render_section(ds, options) for ds in document.datasets)
    note = _note(document)
    if note:
        body.append(f"<footer>{rich_html(note)}</footer>")
    content = "\n".join(part for part in body if part)
    if not options.standalone:
        return _bounded(content + "\n", options)
    description = _description(document)
    head = [
        "<!doctype html>",
        f"<!-- css baseline: {CSS_BASELINE} — evergreen engines, no polyfill -->",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f'<meta name="color-scheme" content="{_color_scheme(options)}">',
        f"<title>{_esc(title)}</title>",
    ]
    if description:
        head.append(f'<meta name="description" content="{_attr(description)}">')
    if options.untrusted:
        head.append(f'<meta http-equiv="Content-Security-Policy" content="{UNTRUSTED_CSP}">')
    head.append(f'<link rel="icon" href="{FAVICON}">')
    head.append(
        f"<style>\n{_theme_css(options)}{_layout_css(document, options)}{_STYLES}{PROSE_CSS}\n</style>"
    )
    if options.htmx_active:
        head.append(
            f'<script src="{HTMX_CDN}" integrity="{HTMX_INTEGRITY}" crossorigin="anonymous" defer></script>'
        )
    head.append("</head>")
    body_classes = " ".join(("mdty-page", layout_class(_document_layout(document, options), options)))
    head.append(f'<body class="{body_classes}"{_htmx_body(options)}>')
    head.append(f"<h1>{_esc(title)}</h1>")
    return _bounded("\n".join([*head, content, "</body>", "</html>", ""]), options)


def _bounded(output: str, options: ConvertOptions) -> str:
    """The rendered text, refused when it exceeds the render limits (untrusted renders only)."""
    if options.untrusted:
        limits = options.effective_limits
        limits.check(Limit.RENDER_BYTES, len(output))
        limits.check(Limit.IMAGES, output.count(_DATA_IMAGE_MARK))
    return output


def _htmx_body(options: ConvertOptions) -> str:
    """``hx-boost`` on the body: navigation and form posts swap in place.

    Harmless without a server (the swap is a normal request), which is why
    htmx is the default; ``--no-htmx`` drops both the runtime and the wiring.
    """
    return ' hx-boost="true" data-htmx="on"' if options.htmx_active else ""


# ---------------------------------------------------------------------------
# Theme
# ---------------------------------------------------------------------------


def _active_theme(options: ConvertOptions):
    """The theme to render with: the requested one, else the built-in default."""
    resolved = options.resources.theme(options.theme) if options.resources else None
    return resolved or DEFAULT_THEME


def _theme_css(options: ConvertOptions) -> str:
    """The active theme as CSS custom properties (``--mdty-<token>``).

    ``auto`` emits the light palette plus a ``prefers-color-scheme: dark``
    override (when the theme has a dark scheme); ``light``/``dark`` emit that
    palette only and pin ``color-scheme`` so native controls follow.
    """
    theme = _active_theme(options)
    requested = options.scheme if options.scheme in ("light", "dark") else "light"
    active = theme.scheme(requested)
    lines = [f":root{{{_token_block(active.tokens)}color-scheme:{requested};}}"]
    if options.scheme == "auto" and theme.dark is not None:
        lines.append(":root{color-scheme:light dark}")
        lines.append(
            "@media (prefers-color-scheme: dark){"
            f":root{{{_token_block(theme.dark.tokens)}color-scheme:dark;}}}}"
        )
    return "\n".join(lines) + "\n"


def _token_block(tokens: Mapping[str, str]) -> str:
    return "".join(f"--mdty-{name}:{value};" for name, value in tokens.items())


def _color_scheme(options: ConvertOptions) -> str:
    """The ``color-scheme`` meta value: both sides for ``auto``, else pinned."""
    return options.scheme if options.scheme in ("light", "dark") else "light dark"


# ---------------------------------------------------------------------------
# Layouts (§10.10)
# ---------------------------------------------------------------------------


def _active_layouts(options: ConvertOptions):
    """The layout index, falling back to the built-in set for hand-built options."""
    resources = options.resources
    if resources is not None and resources.layouts:
        return resources.layouts
    return {layout.id: layout for layout in LAYOUTS}


def _document_layout(document: Document, options: ConvertOptions) -> str:
    """The page layout: the caller's choice, else the document's, else default."""
    if options.layout:
        return options.layout
    for ds in document.datasets:
        if ds.metadata is not None and ds.metadata.layout:
            return ds.metadata.layout
    return DEFAULT_LAYOUT_ID


def layout_class(layout_id: str | None, options: ConvertOptions) -> str:
    """The container class of *layout_id* — ``mdty-layout-<id>``.

    An id no provider declares still yields a class (the strictness lives in
    validation): the page keeps its base styles instead of breaking.
    """
    chosen = layout_id or DEFAULT_LAYOUT_ID
    known = chosen in _active_layouts(options)
    return f"mdty-layout-{chosen if known or not options.resources else DEFAULT_LAYOUT_ID}"


def dataset_layout(ds: Dataset) -> tuple[str | None, int | None]:
    """``@ui.layout(mode=…, columns=…)`` on a dataset → ``(mode, columns)``."""
    annotation = ds.annotation("ui.layout")
    if annotation is None:
        return None, None
    columns = annotation.arg("columns")
    # ``annotation.arg`` returns str | None; only a literal 1-6 is a width.
    width = (
        int(columns)
        if columns is not None and columns.isdigit() and _COLUMNS_MIN <= int(columns) <= _COLUMNS_MAX
        else None
    )
    return annotation.arg("mode") or None, width


def _layout_css(document: Document, options: ConvertOptions) -> str:
    """Provider CSS for every layout the document actually uses (§10.10).

    Emitted wholesale for those ids only, so a page carries exactly the
    layout rules it needs — including rules a third-party layout provider
    shipped, which the renderer never had to know about.
    """
    declarations = _active_layouts(options)
    used: list[str] = [_document_layout(document, options)]
    for ds in document.datasets:
        mode, _ = dataset_layout(ds)
        if mode:
            used.append(mode)
    lines: list[str] = []
    for layout_id in dict.fromkeys(used):
        layout = declarations.get(layout_id)
        if layout is None:
            continue
        lines.append(f".mdty-layout-{layout.id}{{{layout.css}}}")
    return "\n".join(lines) + ("\n" if lines else "")


# ---------------------------------------------------------------------------
# Page-level helpers
# ---------------------------------------------------------------------------


def _document_title(document: Document, options: ConvertOptions) -> str:
    if options.title:
        return options.title
    for ds in document.datasets:
        if ds.metadata is not None and ds.metadata.extra.get("title"):
            return ds.metadata.extra["title"]
    return document.datasets[0].name if document.datasets else "Typed Markdown"


def _description(document: Document) -> str | None:
    for ds in document.datasets:
        if ds.metadata is not None and ds.metadata.description:
            return ds.metadata.description
    return None


def _note(document: Document) -> str | None:
    for ds in document.datasets:
        if ds.metadata is not None and ds.metadata.extra.get("note"):
            return ds.metadata.extra["note"]
    return None


# ---------------------------------------------------------------------------
# Dataset rendering
# ---------------------------------------------------------------------------


def render_section(ds: Dataset, options: ConvertOptions) -> str:
    """One section as a ``<section>`` element — the preview's patch unit, so it carries the node contract:
    ``data-mdty-node`` (its id) and, when the source positions are known, ``data-mdty-lines``."""
    mode, columns = dataset_layout(ds)
    classes = ["dataset", layout_class(mode, options)] if mode else ["dataset"]
    style = f' style="--mdty-cols:{columns}"' if columns else ""
    node = {"data-mdty-node": ds.id or _slug(ds.name)}
    if ds.line:
        node["data-mdty-lines"] = f"{ds.line}-{ds.end_line or ds.line}"
    marks = "".join(f' {key}="{_attr(value)}"' for key, value in node.items())
    parts = [
        f'<section class="{" ".join(classes)}" id="{_attr(ds.id or _slug(ds.name))}"{marks}{style}>',
        f"<h2>{_esc(ds.name)}</h2>",
    ]
    if ds.description:
        parts.append(f'<p class="legend">{_join_rich(ds.description)}</p>')
    if ds.metadata is not None and ds.metadata.source:
        parts.append(f'<p class="source">Source: {rich_html(ds.metadata.source)}</p>')
    legend = _render_legend(ds)
    if legend:
        parts.append(legend)
    content = ds.content()
    parts.extend(_render_item(item, ds, options) for item in content.before_table)
    if ds.columns:
        parts.append(render_dataset_body(ds, options))
    parts.extend(_render_item(item, ds, options) for item in content.after_table)
    parts.append("</section>")
    return "\n".join(part for part in parts if part)


def _render_item(item: Item, ds: Dataset, options: ConvertOptions) -> str:
    """One content item of a section, in document order: prose, a block, an embed or an include."""
    if isinstance(item, Prose):
        return render_prose(item, heading_offset=SECTION_HEADING_OFFSET)
    if isinstance(item, Block):
        return _render_block(item, ds, options) or ""
    if isinstance(item, Include):
        return f'<p class="embed-note">include <code>{_esc(item.ref)}</code> is not expanded</p>'
    return render_embed(item, options)


def render_dataset_body(ds: Dataset, options: ConvertOptions) -> str:
    """The dataset's table — grouped under ``@ui.table``, plain otherwise.

    Public because other targets compose it: the reveal deck renders a
    dataset as a slide body (§10.9) exactly as the page renders its section.
    """
    table_spec = _table_spec(ds)
    if table_spec is not None:
        return _render_grouped_table(ds, table_spec, options)
    return _render_plain_table(ds, options)


def _render_block(block: Block, ds: Dataset, options: ConvertOptions) -> str | None:
    """Dispatch a block to its plugin's renderer for ``html``."""
    if options.render_block is None:
        return None
    return options.render_block(block, ds, "html")


def render_embed(embed: Embed, options: ConvertOptions) -> str:
    """Render one embedded payload (§10.5).

    Images become data URIs (bytes travel inside the page); ``svg`` and
    ``html`` are emitted inline for a **trusted** document — the document is
    trusted input, the same way the rest of the file is; everything else
    becomes a ``<pre>`` block (the ``mermaid`` convention), and undecodable
    payloads degrade to a note. An **untrusted** render (``options.untrusted``)
    never inlines a payload: see :func:`_render_embed_untrusted`.
    """
    syntax = options.resolve_syntax(embed.syntax) if options.resolve_syntax else None
    mime = syntax.mime if syntax is not None else ""
    limits = options.effective_limits
    caption = f"<figcaption>{_esc(embed.syntax)} embed</figcaption>"
    try:
        if options.untrusted:
            return _render_embed_untrusted(embed, mime, syntax, options, caption)
        if mime.startswith("image/") and embed.syntax != "svg":
            data = base64.b64encode(embed.to_bytes(limits=limits)).decode("ascii")
            return (
                f'<figure class="embed image">'
                f'<img src="data:{_attr(mime)};base64,{data}" alt="{_attr(embed.syntax)} embed"/>'
                f"{caption}</figure>"
            )
        if embed.syntax in INLINE_SYNTAXES:
            return f'<figure class="embed {_esc(embed.syntax)}">{embed.to_text(limits=limits)}</figure>'
        return _render_embed_text(embed, syntax, options, caption)
    except MdtyError as exc:
        return (
            f'<p class="embed-note error">embedded {_esc(embed.syntax)} could not be decoded: '
            f"{_esc(str(exc))}</p>"
        )


def _render_embed_text(embed: Embed, syntax: Syntax | None, options: ConvertOptions, caption: str) -> str:
    """A text-ish payload as a ``<pre>`` block (mermaid keeps its hook class), or a size note for binary."""
    limits = options.effective_limits
    if embed.syntax == "mermaid":
        return (
            f'<figure class="embed mermaid"><pre class="mermaid">{_esc(embed.to_text(limits=limits))}</pre>'
            f"{caption}</figure>"
        )
    if syntax is not None and syntax.kind is SyntaxKind.BINARY:
        return f'<p class="embed-note">embedded {_esc(embed.syntax)} — {embed.size(limits=limits)} bytes</p>'
    return (
        f'<figure class="embed"><pre><code class="language-{_attr(embed.syntax)}">'
        f"{_esc(embed.to_text(limits=limits))}</code></pre>{caption}</figure>"
    )


def _render_embed_untrusted(
    embed: Embed, mime: str, syntax: Syntax | None, options: ConvertOptions, caption: str
) -> str:
    """One payload for a document nobody vouches for: inert by construction (SPEC §15.2).

    ``html`` and ``js`` are shown as escaped code, never inlined. ``svg`` is an ``<img>`` data URI —
    an image cannot run script. A raster image is inlined only when its MIME type is on
    :data:`UNTRUSTED_RASTER_MIMES` and it fits ``image_bytes``; anything else is a labelled note.
    """
    limits = options.effective_limits
    if embed.syntax == "svg" or mime in UNTRUSTED_RASTER_MIMES:
        image_mime = SVG_MIME if embed.syntax == "svg" else mime
        data = embed.to_bytes(limits=limits)
        if len(data) > limits.image_bytes:
            return f'<p class="embed-note warning">embedded {_esc(embed.syntax)} image omitted — over the image size limit</p>'
        encoded = base64.b64encode(data).decode("ascii")
        return (
            f'<figure class="embed image">'
            f'<img src="data:{_attr(image_mime)};base64,{encoded}" alt="{_attr(embed.syntax)} embed"/>'
            f"{caption}</figure>"
        )
    if mime.startswith("image/"):
        return f'<p class="embed-note warning">embedded {_esc(embed.syntax)} image omitted — type not allowed</p>'
    return _render_embed_text(embed, syntax, options, caption)


def _render_legend(ds: Dataset) -> str:
    items: list[str] = []
    for col in ds.columns:
        if col.annotation("ui.legend") is None:
            continue
        colors = _color_map(col)
        shapes = _shape_map(col)
        values = [str(v) for v in col.type_spec.enum] if col.type_spec.enum else _distinct_values(ds, col)
        for value in values:
            color = colors.get(value, _ACCENT)
            css_class = "swatch" if shapes.get(value, "circle") == "circle" else "swatch square"
            label = cell_text(col, value)
            items.append(
                f'<span class="legend-item"><i class="{css_class}" style="background:{color}"></i>{_esc(label)}</span>'
            )
    if not items:
        return ""
    return '<div class="legend-bar">' + "".join(items) + "</div>"


# ── Grouped (``@ui.table``) view ────────────────────────────────────────────


def _render_grouped_table(ds: Dataset, spec: _TableSpec, options: ConvertOptions) -> str:
    group_idx = ds.column_index(spec.group)
    if group_idx is None:
        raise MdtyConversionError(f"{ds.name}: @ui.table(group={spec.group!r}) — no such column")
    summary_idx = ds.column_index(spec.summary) if spec.summary else None
    body_idx = ds.column_index(spec.body) if spec.body else None
    hidden = {i for i in (summary_idx, body_idx) if i is not None}
    visible = [i for i in range(len(ds.columns)) if i not in hidden]
    sub_columns = [i for i in visible if i != group_idx]

    members: dict[object, list[int]] = {}
    for ri, row in enumerate(ds.rows):
        members.setdefault(row[group_idx], []).append(ri)

    rows_html: list[str] = []
    for key in _ordered_group_keys(ds.columns[group_idx], list(members)):
        group_members = members.get(key, [])
        rows_html.append(_group_row(ds, spec, visible, group_idx, key, group_members, options))
        if group_members and summary_idx is not None and body_idx is not None:
            rows_html.append(
                _details_row(ds, sub_columns, summary_idx, body_idx, group_idx, group_members, options)
            )

    header = "".join(f"<th>{_esc(ds.columns[i].label)}</th>" for i in visible)
    return (
        '<table class="grid">\n<thead><tr>'
        + header
        + "</tr></thead>\n<tbody>\n"
        + "\n".join(rows_html)
        + "\n</tbody>\n</table>"
    )


def _group_row(
    ds: Dataset,
    spec: _TableSpec,
    visible: list[int],
    group_idx: int,
    key: object,
    members: list[int],
    options: ConvertOptions,
) -> str:
    quiet = not members
    classes = ' class="quiet"' if quiet else ""
    cells: list[str] = []
    for ci in visible:
        col = ds.columns[ci]
        if ci == group_idx:
            cell = f'<td class="group">{_esc(cell_text(col, key))}'
            if spec.badge and len(members) > 1:
                cell += f'<span class="badge">{len(members)}</span>'
            cell += "</td>"
            cells.append(cell)
            continue
        check = _check_style(col)
        if check is not None:
            cells.append(_check_cell(check, _union_check(ds, ci, members), options))
        else:
            cells.append(f"<td>{_union_cell(ds, ci, members, spec.rollup, options)}</td>")
    return f"<tr{classes}>" + "".join(cells) + "</tr>"


def _details_row(
    ds: Dataset,
    sub_columns: list[int],
    summary_idx: int,
    body_idx: int,
    group_idx: int,
    members: list[int],
    options: ConvertOptions,
) -> str:
    rows: list[str] = []
    events: list[str] = []
    for ri in members:
        row = ds.rows[ri]
        tooltip = _row_tooltip(ds, ri, summary_idx, body_idx)
        cells: list[str] = []
        for ci in sub_columns:
            col = ds.columns[ci]
            check = _check_style(col)
            if check is not None:
                cells.append(_check_cell(check, bool(row[ci]), options))
            else:
                cells.append(f"<td>{_cell_html(row[ci], col, options, (ds, row))}</td>")
        rows.append(f'<tr title="{_attr(tooltip)}">' + "".join(cells) + "</tr>")
        title_html = _cell_html(row[summary_idx], ds.columns[summary_idx], options)
        body_html = _cell_html(row[body_idx], ds.columns[body_idx], options)
        events.append(f'<p class="event"><strong>{title_html}</strong> \u2014 {body_html}</p>')

    caption = f"{len(members)} change" + ("" if len(members) == 1 else "s")
    return (
        '<tr class="detail"><td colspan="'
        + str(len(sub_columns) or 1)
        + f'"><details><summary>{caption}</summary>'
        + '<table class="sub"><tbody>'
        + "".join(rows)
        + "</tbody></table>"
        + "".join(events)
        + "</details></td></tr>"
    )


def _union_check(ds: Dataset, ci: int, members: list[int]) -> bool:
    return any(bool(ds.rows[ri][ci]) for ri in members)


def _union_cell(ds: Dataset, ci: int, members: list[int], rollup: str, options: ConvertOptions) -> str:
    col = ds.columns[ci]
    if rollup == "first" and members:
        return _cell_html(ds.rows[members[0]][ci], col, options)
    if rollup == "last" and members:
        return _cell_html(ds.rows[members[-1]][ci], col, options)
    seen: list[str] = []
    for ri in members:
        label = cell_text(col, ds.rows[ri][ci])
        if label and label not in seen:
            seen.append(label)
    return _UNION_SEPARATOR.join(_esc(label) for label in seen)


def _ordered_group_keys(column: Column, present: list[object]) -> list[object]:
    """Group keys in display order, filling a bounded range when declared."""
    values = [v for v in present if v is not None and v is not MISSING and v is not NA and v is not UNKNOWN]
    spec = column.type_spec
    if spec.range is not None and spec.scalar in (ScalarType.INT, ScalarType.FLOAT) and _all_numeric(values):
        lo, hi = (int(spec.range[0]), int(spec.range[1]))
        filled: list[object] = list(range(lo, hi + 1))
        return sorted(set(values) | set(filled), key=_display_key(column))
    missing = [v for v in present if v not in values]
    return sorted(values, key=_display_key(column)) + missing


def _display_key(column: Column):
    def key(value: object) -> str:
        return cell_text(column, value)

    return key


def _all_numeric(values: list[object]) -> bool:
    return all(isinstance(v, (int, float)) and not (isinstance(v, float) and math.isnan(v)) for v in values)


# ── Plain view ──────────────────────────────────────────────────────────────


def _render_plain_table(ds: Dataset, options: ConvertOptions) -> str:
    header = "".join(f"<th>{_esc(c.label)}</th>" for c in ds.columns if c.annotation("ui.hidden") is None)
    rows: list[str] = []
    for row in ds.rows:
        cells: list[str] = []
        for value, col in zip(row, ds.columns, strict=True):
            if col.annotation("ui.hidden") is not None:
                continue
            check = _check_style(col)
            cells.append(
                _check_cell(check, bool(value), options)
                if check is not None
                else f"<td>{_cell_html(value, col, options, (ds, row))}</td>"
            )
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return (
        f'<table class="grid">\n<thead><tr>{header}</tr></thead>\n<tbody>\n'
        + "\n".join(rows)
        + "\n</tbody>\n</table>"
    )


# ── The ``cards`` block ────────────────────────────────────────────────────


def render_cards_block(block: Block, ds: Dataset, options: ConvertOptions) -> str | None:
    """Render a ``cards`` block: one card per row (§10.8).

    ``title`` names the heading column; ``body``, ``media``, ``icon`` and
    ``href`` are optional and also name columns — ``media`` takes an embed
    (image/svg), ``icon`` a glyph name or an emoji shortcode, ``href`` a URL
    (the card becomes a link; ``hx-boost`` on the body makes it a swap).
    ``columns`` is a literal grid width, not a column reference.
    """
    title_idx = ds.column_index(block.properties.get("title", ""))
    if title_idx is None:
        raise MdtyConversionError(f"{ds.name}: cards block requires title=<column>")
    optional = {
        key: ds.column_index(block.properties[key])
        for key in ("body", "media", "icon", "href")
        if key in block.properties
    }
    columns = _grid_columns(block.properties.get("columns"))

    cards: list[str] = []
    for row in ds.rows:
        title = _cell_html(row[title_idx], ds.columns[title_idx], options, (ds, row))
        parts: list[str] = []
        icon_idx = optional.get("icon")
        icon_value = row[icon_idx] if icon_idx is not None else None
        if isinstance(icon_value, str):
            parts.append(f'<span class="card-icon">{render_glyph_any(icon_value.strip(), options)}</span>')
        media_idx = optional.get("media")
        if media_idx is not None and not _is_empty(row[media_idx]):
            parts.append(
                f'<span class="card-media">{_cell_html(row[media_idx], ds.columns[media_idx], options)}</span>'
            )
        parts.append(f'<span class="card-title">{title}</span>')
        body_idx = optional.get("body")
        if body_idx is not None:
            body = _cell_html(row[body_idx], ds.columns[body_idx], options)
            if body:
                parts.append(f'<span class="card-body">{body}</span>')
        content = "".join(parts)
        href_idx = optional.get("href")
        href = str(row[href_idx]) if href_idx is not None and not _is_empty(row[href_idx]) else ""
        if href:
            cards.append(f'<a class="card" href="{_attr(href)}">{content}</a>')
        else:
            cards.append(f'<article class="card">{content}</article>')

    heading = block.properties.get("heading")
    head = f"<h3>{rich_html(heading)}</h3>" if heading else ""
    return f'<section class="mdty-cards" style="--mdty-cols:{columns}">{head}{"".join(cards)}</section>'


def _grid_columns(value: str | None) -> int:
    """``columns:`` as a grid width — a literal 1-6, defaulting quietly."""
    if value is not None and value.isdigit() and 1 <= int(value) <= _HEADING_LEVEL_MAX:
        return int(value)
    return _CARD_COLUMNS


# ── The ``panes`` block ────────────────────────────────────────────────────


def render_panes_block(block: Block, ds: Dataset, options: ConvertOptions) -> str | None:
    """Render a ``panes`` block: one disclosure pane per row (§10.8).

    Native ``<details name=…>`` gives exclusive panes with no script; when a
    row has a ``src`` (a URL), htmx fetches that pane's body on first open —
    the one behaviour a static page cannot do itself.
    """
    title_idx = ds.column_index(block.properties.get("title", ""))
    if title_idx is None:
        raise MdtyConversionError(f"{ds.name}: panes block requires title=<column>")
    body_idx = ds.column_index(block.properties["body"]) if "body" in block.properties else None
    icon_idx = ds.column_index(block.properties["icon"]) if "icon" in block.properties else None
    src_idx = ds.column_index(block.properties["src"]) if "src" in block.properties else None

    group = f"panes-{_slug(ds.name)}"
    panes: list[str] = []
    for ri, row in enumerate(ds.rows):
        pane_id = f"{group}-{ri}"
        icon = ""
        icon_value = row[icon_idx] if icon_idx is not None else None
        if isinstance(icon_value, str):
            icon = f'<span class="pane-icon">{render_glyph_any(icon_value.strip(), options)}</span>'
        summary = f"<summary>{icon}{_cell_html(row[title_idx], ds.columns[title_idx], options)}</summary>"
        src = str(row[src_idx]) if src_idx is not None and not _is_empty(row[src_idx]) else ""
        attrs = f' name="{_attr(group)}"'
        if ri == 0:
            attrs += " open"
        if src and options.htmx_active:
            attrs += (
                f' hx-get="{_attr(src)}" hx-trigger="toggle once" hx-swap="innerHTML"'
                f' hx-target="#{_attr(pane_id)}"'
            )
        body = _cell_html(row[body_idx], ds.columns[body_idx], options) if body_idx is not None else ""
        if src and not body:
            body = (
                f'<p class="pane-hint">{_esc(src)} loads when this pane opens</p>'
                if options.htmx_active
                else f'<p class="pane-hint">content: <code>{_esc(src)}</code> (htmx disabled)</p>'
            )
        panes.append(
            f'<details class="pane"{attrs}>{summary}<div class="pane-body" id="{_attr(pane_id)}">{body}</div></details>'
        )

    heading = block.properties.get("heading")
    head = f"<h3>{rich_html(heading)}</h3>" if heading else ""
    return f'<section class="mdty-panes">{head}{"".join(panes)}</section>'


# ── The ``timeline`` block ─────────────────────────────────────────────────


def render_timeline_block(block: Block, ds: Dataset, options: ConvertOptions) -> str | None:
    """Render a ``timeline`` block for the ``html`` target (see ``web.py``).

    The block's properties bind the generic component to the dataset:
    ``x`` (required), ``marker`` and ``lanes`` — the same vocabulary the
    ``ui.timeline`` concept documents.
    """
    x_name = block.properties.get("x", "")
    x_idx = ds.column_index(x_name)
    if x_idx is None:
        raise MdtyConversionError(f"{ds.name}: timeline block x={x_name!r} — no such column")
    lane_cols = _lane_columns(ds, _lane_names(block))
    marker_name = block.properties.get("marker")
    marker_idx = ds.column_index(marker_name) if marker_name else None
    if marker_name and marker_idx is None:
        raise MdtyConversionError(f"{ds.name}: timeline block marker={marker_name!r} — no such column")
    if not lane_cols and marker_idx is None:
        # Nothing to hang lanes from: say so instead of failing the
        # conversion (§10.3 — renderers degrade, they do not raise).
        return (
            '<p class="embed-note warning">timeline needs at least one check (bool) column '
            "— annotate one with <code>@ui.check</code> — or a <code>marker:</code> column</p>"
        )
    colors = _color_map(ds.columns[marker_idx]) if marker_idx is not None else {}
    shapes = _shape_map(ds.columns[marker_idx]) if marker_idx is not None else {}

    lane_specs = _lane_specs(ds, lane_cols, marker_idx)
    xs = _timeline_xs(ds, x_idx)
    positions = _x_positions(xs)
    height = len(lane_specs) * _LANE_HEIGHT + _TICK_GUTTER

    parts: list[str] = [
        f'<svg viewBox="0 0 {_CHART_WIDTH} {height}" role="img" '
        f'aria-label="{_attr(ds.name)} timeline" class="timeline-svg">'
    ]
    for value, x in positions.items():
        parts.append(f'<line class="tick" x1="{x:.1f}" x2="{x:.1f}" y1="0" y2="{height - _TICK_GUTTER}"/>')
        parts.append(
            f'<text class="tick-label" x="{x:.1f}" y="{height - 4}" text-anchor="middle">{_esc(value)}</text>'
        )
    for lane_no, (label, _members) in enumerate(lane_specs):
        cy = lane_no * _LANE_HEIGHT + _LANE_HEIGHT / 2
        parts.append(
            f'<line class="lane" x1="{_LABEL_GUTTER}" x2="{_CHART_WIDTH - 4}" y1="{cy:.1f}" y2="{cy:.1f}"/>'
        )
        parts.append(
            f'<text class="lane-label" x="{_LABEL_GUTTER - 8}" y="{cy + 4:.1f}" text-anchor="end">'
            f"{_esc(label)}</text>"
        )

    # Markers: one per member row; several members at the same (x, lane)
    # fan out horizontally.
    for lane_no, (_label, members) in enumerate(lane_specs):
        cy = lane_no * _LANE_HEIGHT + _LANE_HEIGHT / 2
        by_x: dict[object, list[int]] = {}
        for ri in members:
            by_x.setdefault(ds.rows[ri][x_idx], []).append(ri)
        for x_value, row_indices in sorted(by_x.items(), key=lambda item: str(item[0])):
            x = positions.get(x_value)
            if x is None:
                continue
            for slot, ri in enumerate(row_indices):
                offset = (slot - (len(row_indices) - 1) / 2) * _MARKER_SPACING
                parts.append(_marker(ds, ri, x + offset, cy, marker_idx, colors, shapes))

    parts.append("</svg>")
    return (
        '<figure class="timeline">'
        + "\n".join(parts)
        + "<figcaption>Each marker is one change; hover a marker for detail.</figcaption>"
        + "</figure>"
    )


def _lane_names(block: Block) -> tuple[str, ...]:
    return tuple(name.strip() for name in (block.properties.get("lanes") or "").split(",") if name.strip())


def _lane_specs(ds: Dataset, lane_cols: list[int], marker_idx: int | None) -> list[tuple[str, list[int]]]:
    """Lanes as ``(label, member rows)`` — check columns, or marker values.

    Check columns give one lane per feature (the usual timeline).  With no
    check columns the *marker's own values* become the lanes — the rows where
    that value appears — so a dataset with a marker column still draws.
    """
    if lane_cols:
        return [
            (ds.columns[ci].label, [ri for ri, row in enumerate(ds.rows) if bool(row[ci])])
            for ci in lane_cols
        ]
    if marker_idx is None:
        return []
    values: list[object] = []
    for row in ds.rows:
        value = row[marker_idx]
        if value is None or _is_empty(value) or value in values:
            continue
        values.append(value)
    return [
        (str(value), [ri for ri, row in enumerate(ds.rows) if row[marker_idx] == value]) for value in values
    ]


def _lane_columns(ds: Dataset, lanes: tuple[str, ...]) -> list[int]:
    if lanes:
        indices: list[int] = []
        for name in lanes:
            idx = ds.column_index(name)
            if idx is None:
                raise MdtyConversionError(f"{ds.name}: timeline block lanes={name!r} — no such column")
            indices.append(idx)
        return indices
    return [i for i, col in enumerate(ds.columns) if col.annotation("ui.check") is not None]


def _timeline_xs(ds: Dataset, x_idx: int) -> list[object]:
    column = ds.columns[x_idx]
    values = [row[x_idx] for row in ds.rows if not _is_empty(row[x_idx])]
    spec = column.type_spec
    if spec.range is not None and spec.scalar in (ScalarType.INT, ScalarType.FLOAT) and _all_numeric(values):
        lo, hi = int(spec.range[0]), int(spec.range[1])
        return list(range(lo, hi + 1))
    return sorted(set(values), key=str)


def _x_positions(xs: list[object]) -> dict[object, float]:
    """Map each x value to a pixel centre (first value at the label gutter)."""
    span = _CHART_WIDTH - _LABEL_GUTTER - _TICK_GUTTER
    if not xs:
        return {}
    if len(xs) == 1:
        return {xs[0]: _LABEL_GUTTER + span / 2}
    step = span / (len(xs) - 1)
    return {value: _LABEL_GUTTER + index * step for index, value in enumerate(xs)}


def _marker(
    ds: Dataset,
    ri: int,
    cx: float,
    cy: float,
    marker_idx: int | None,
    colors: dict[str, str],
    shapes: dict[str, str],
) -> str:
    marker_value = str(ds.rows[ri][marker_idx]) if marker_idx is not None else ""
    color = colors.get(marker_value, _ACCENT)
    shape = shapes.get(marker_value, "circle")
    tooltip = _marker_tooltip(ds, ri, marker_idx)
    # Through the *style* attribute, not the presentation attribute: only CSS
    # declarations resolve `var(--mdty-…)` (a theme token would be dropped).
    common = f'class="marker" style="fill:{_attr(color)}"'
    if shape == "square":
        r = _MARKER_RADIUS
        body = f'<rect x="{cx - r:.1f}" y="{cy - r:.1f}" width="{2 * r:.1f}" height="{2 * r:.1f}" rx="1" {common}/>'
    elif shape == "diamond":
        r = _MARKER_RADIUS + 1
        body = f'<polygon points="{cx:.1f},{cy - r:.1f} {cx + r:.1f},{cy:.1f} {cx:.1f},{cy + r:.1f} {cx - r:.1f},{cy:.1f}" {common}/>'
    elif shape == "triangle":
        r = _MARKER_RADIUS + 1
        body = f'<polygon points="{cx:.1f},{cy - r:.1f} {cx + r:.1f},{cy + r * 0.8:.1f} {cx - r:.1f},{cy + r * 0.8:.1f}" {common}/>'
    else:
        body = f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{_MARKER_RADIUS}" {common}/>'
    return _with_tooltip(body, tooltip)


def _with_tooltip(svg_shape: str, tooltip: str) -> str:
    """Wrap an SVG marker element so it carries a native ``<title>`` tooltip."""
    name = svg_shape.split("<", 2)[1].split()[0]
    return f"{svg_shape[:-2]}><title>{_esc(tooltip)}</title></{name}>"


def _marker_tooltip(ds: Dataset, ri: int, marker_idx: int | None) -> str:
    row = ds.rows[ri]
    title = ""
    body = ""
    details = ds.annotation("ui.details")
    if details is not None:
        title, body = _row_detail_text(ds, ri, details.arg("summary"), details.arg("body"))
    marker_label = "" if marker_idx is None else str(row[marker_idx])
    head = " \u00b7 ".join(part for part in (marker_label, title) if part)
    return f"{head} \u2014 {body}" if body else head


def _row_tooltip(ds: Dataset, ri: int, summary_idx: int, body_idx: int) -> str:
    title, body = _row_detail_text(ds, ri, ds.columns[summary_idx].name, ds.columns[body_idx].name)
    if title and body:
        return f"{title} \u2014 {body}"
    return title or body


def _row_detail_text(
    ds: Dataset, ri: int, summary_name: str | None, body_name: str | None
) -> tuple[str, str]:
    row = ds.rows[ri]
    title = ""
    body = ""
    if summary_name is not None:
        idx = ds.column_index(summary_name)
        if idx is not None and not _is_empty(row[idx]):
            title = to_plain(str(row[idx]))
    if body_name is not None:
        idx = ds.column_index(body_name)
        if idx is not None and not _is_empty(row[idx]):
            body = to_plain(str(row[idx]))
    return title, body


# ---------------------------------------------------------------------------
# Annotation resolution
# ---------------------------------------------------------------------------


def _table_spec(ds: Dataset) -> _TableSpec | None:
    annotation = ds.annotation("ui.table")
    if annotation is None:
        return None
    group = annotation.arg("group")
    if not group:
        raise MdtyConversionError(f"{ds.name}: @ui.table requires a group=<column> argument")
    details = ds.annotation("ui.details")
    return _TableSpec(
        group=group,
        rollup=annotation.arg("rollup") or "union",
        badge=ds.annotation("ui.badge") is not None,
        summary=details.arg("summary") if details else None,
        body=details.arg("body") if details else None,
    )


def _check_style(col: Column) -> tuple[str, str] | None:
    """``(glyph, tone)`` when the column renders as a check marker."""
    annotation = col.annotation("ui.check")
    if annotation is None:
        return None
    glyph = annotation.arg("glyph") or _GLYPH_DEFAULT
    tone = annotation.arg("tone") or "accent"
    return glyph, tone if tone in _TONES else "accent"


def _check_cell(style: tuple[str, str], present: bool, options: ConvertOptions | None = None) -> str:
    glyph, tone = style
    if not present:
        return '<td class="check"></td>'
    # ``glyph=`` names either an icon from a provider or a literal character.
    icon = options.resources.icon(glyph) if options is not None and options.resources else None
    body = render_icon(icon) if icon is not None else _esc(glyph)
    return f'<td class="check {tone}">{body}</td>'


def cell_text(col: Column, value: object) -> str:
    """Display label for a value — ``@ui.label`` overrides, sentinels are blank."""
    if value is None or _is_empty(value):
        return ""
    if isinstance(value, Embed):
        return f"embed({value.syntax})"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    raw = str(value)
    for annotation in col.type_spec.annotations:
        if annotation.concept == "ui.label" and annotation.arg("value") == raw:
            return annotation.arg("label") or raw
    return raw


def _color_map(col: Column) -> dict[str, str]:
    """Per-value colours: ``@css.color(value=…, color=#hex | token=accent)``."""
    mapping: dict[str, str] = {}
    for annotation in col.type_spec.annotations:
        if annotation.concept != "css.color":
            continue
        value, color, token = annotation.arg("value"), annotation.arg("color"), annotation.arg("token")
        if not value:
            continue
        if token:
            reference = _TOKEN_VARS.get(token)
            if reference is not None:
                mapping[value] = reference
        elif color and _SAFE_CSS_COLOR.match(color):
            mapping[value] = color
    return mapping


def _self_colour(col: Column) -> bool:
    """``@css.color`` with no ``value=``: every cell names its own colour token.

    This is the binding a design-system table needs — the column lists token
    names and each row shows the token it names.
    """
    return any(
        annotation.concept == "css.color" and not annotation.arg("value")
        for annotation in col.type_spec.annotations
    )


def _cell_tone(col: Column, value: object) -> tuple[str, bool] | None:
    """``(colour, as_text)`` for a cell, from ``@css.color`` (§10.7).

    Two forms, and the difference is *what carries the colour*:

    * the per-value map (``value=ok, token=positive``) colours the **text** —
      a state, a severity, anything read as a word;
    * the self-naming form (no ``value=``) puts a **swatch** beside the text,
      which stays readable — a token reference table names `bg` and
      `accent-text`, colours that no text on the page could show.

    Either way the reference is a theme variable, so the cell follows the
    palette.  ``None`` means the cell keeps the theme's own text colour.
    """
    raw = str(value)
    mapped = _color_map(col).get(raw)
    if mapped is not None:
        return mapped, True
    if _self_colour(col):
        reference = _TOKEN_VARS.get(raw.strip())
        if reference is not None:
            return reference, False
    return None


def _shape_map(col: Column) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for annotation in col.type_spec.annotations:
        if annotation.concept != "ui.marker":
            continue
        value, shape = annotation.arg("value"), annotation.arg("shape")
        if value and shape:
            mapping[value] = shape
    return mapping


def _distinct_values(ds: Dataset, col: Column) -> list[str]:
    idx = ds.column_index(col.name)
    if idx is None:
        return []
    seen: list[str] = []
    for row in ds.rows:
        label = cell_text(col, row[idx])
        if label and label not in seen:
            seen.append(label)
    return seen


# ---------------------------------------------------------------------------
# Value → HTML
# ---------------------------------------------------------------------------


def _cell_html(
    value: object,
    col: Column,
    options: ConvertOptions,
    row: tuple[Dataset, Sequence[object]] | None = None,
) -> str:
    """One cell as HTML. ``row`` (the dataset and the row's values) lets a column that needs its
    neighbours — ``@ui.avatar`` reads its image / hash / domain columns — resolve them."""
    if value is None or _is_empty(value):
        return ""
    if row is not None and col.annotation("ui.avatar") is not None and isinstance(value, str):
        return _avatar_cell(value, col, row[0], row[1], options)
    inner = _cell_inner(value, col, options)
    tone = _cell_tone(col, value)
    if tone is None:
        return inner
    colour, as_text = tone
    if as_text:
        return f'<span class="tone" style="color:{colour}">{inner}</span>'
    return f'<span class="tone"><i class="swatch" style="background:{colour}"></i>{inner}</span>'


# ── Avatars (§10.7) ────────────────────────────────────────────────────────

#: Remote avatars nested in one cell (each a fallback for the one above); more are dropped.
_AVATAR_FALLBACK_LAYERS = 3
_AVATAR_DEFAULT_SIZE = 24


def _row_text(ds: Dataset, row: Sequence[object], column: str | None) -> str:
    """The row's value in *column* as plain text ('' when the column is absent, empty or a sentinel)."""
    if not column:
        return ""
    idx = ds.column_index(column)
    if idx is None or idx >= len(row):
        return ""
    value = row[idx]
    if value is None or _is_empty(value) or not isinstance(value, str):
        return ""
    return value.strip()


def _avatar_cell(name: str, col: Column, ds: Dataset, row: Sequence[object], options: ConvertOptions) -> str:
    """An entity label with its avatar, degrading through the provider chain without a script.

    Remote avatars nest as ``<object data=url>…</object>``: a browser renders an object's *content* when
    the resource fails to load, so a Gravatar 404 (``d=404``), a blocked CDN or a dead photo URL falls
    through to the next provider — and, innermost, to the offline initials ``<img>`` that always loads.
    (An ``<img>`` cannot do this: a broken one shows the broken-image glyph, not nothing, and an
    ``onerror`` handler is a script the untrusted CSP forbids.) Self-contained avatars — a ``data:``
    image or the initials — are a plain ``<img>`` and end the chain: nothing after them can be needed.
    """
    annotation = col.annotation("ui.avatar")
    resources = options.resources
    label = rich_html(name)
    if annotation is None or resources is None:
        return label
    size_arg = annotation.arg("size") or ""
    size = (
        int(size_arg)
        if size_arg.isdigit() and _AVATAR_SIZE_MIN <= int(size_arg) <= _AVATAR_SIZE_MAX
        else _AVATAR_DEFAULT_SIZE
    )
    request = AvatarRequest(
        name=name.strip(),
        kind=annotation.arg("kind") or "user",
        seed=_row_text(ds, row, annotation.arg("seed")),
        src=_row_text(ds, row, annotation.arg("src")),
        gravatar_hash=_row_text(ds, row, annotation.arg("hash")),
        domain=_row_text(ds, row, annotation.arg("domain")),
        size=size,
        offline=options.untrusted or not options.avatar_network,
    )
    chain = [p.strip() for p in re.split(r"[+,]", annotation.arg("providers") or "") if p.strip()] or None
    kind = resources.avatar_kind(request.kind)
    remote: list[Avatar] = []
    final: Avatar | None = None
    for avatar in resources.avatars(request, chain):
        if avatar.network:
            if len(remote) < _AVATAR_FALLBACK_LAYERS:
                remote.append(avatar)
        else:
            final = avatar
            break
    if final is None:
        # Always end on the offline mark, whatever chain the document wrote.
        offline = resources.avatars(replace(request, offline=True), ["initials"])
        final = offline[0] if offline else None
    shape = annotation.arg("shape") or "auto"
    if shape == "auto":
        shape = kind.shape if kind is not None else "circle"
    inner = (
        f'<img src="{_attr(final.url)}" alt="" width="{size}" height="{size}" decoding="async">'
        if final
        else ""
    )
    # A row's own photo URL can name any host, and an <object> runs whatever document it is handed (an SVG
    # with a script): so it is never an <object>. It is a CSS background laid over the chain — an image
    # loaded that way cannot execute — and a failed load is transparent, revealing the fallbacks beneath.
    photo = next((a for a in remote if a.provider == "src"), None)
    for avatar in reversed([a for a in remote if a is not photo]):
        inner = f'<object data="{_attr(avatar.url)}" aria-hidden="true" tabindex="-1">{inner}</object>'
    if photo is not None:
        css_url = quote(photo.url, safe=":/?&=%#@+,;~!*$")  # no quote, paren, space or backslash survives
        inner += f'<span class="mdty-avatar-photo" style="background-image:url({_attr(css_url)})"></span>'
    first = remote[0] if remote else final
    return (
        '<span class="mdty-avatar-cell">'
        f'<span class="mdty-avatar mdty-avatar-{_attr(shape)}" role="img" aria-label="{_attr(name.strip())}" '
        f'data-avatar="{_attr(first.provider if first else "none")}" style="--mdty-avatar-size:{size}px">'
        f"{inner}</span>"
        f'<span class="mdty-avatar-name">{label}</span></span>'
    )


def _nested_html(value: Mapping[str, object], col: Column, options: ConvertOptions) -> str:
    """A nested object as inline ``key: value`` pairs (§3.3).

    A structure is *data*, not a string: rendering it as a JSON blob made the
    cell unreadable and hid the keys that make it structured.  Keys render
    quiet, values go through the ordinary cell rules — so a nested glyph, an
    embedded payload or another object still works, to any depth.
    """
    pairs = "".join(
        f'<span class="pair"><i class="key">{_esc(key)}:</i>{_cell_inner(item, col, options)}</span>'
        for key, item in value.items()
    )
    return f'<span class="nested">{pairs}</span>'


def _cell_inner(value: object, col: Column, options: ConvertOptions) -> str:
    glyph_spec = _glyph_spec(col)
    if glyph_spec is not None and isinstance(value, str) and not isinstance(value, bool):
        concept, fixed = glyph_spec
        name = fixed or value.strip().strip(":")
        if concept == "ui.glyph":
            return render_glyph_any(name, options)
        return render_glyph(concept, name, options)
    if isinstance(value, Embed):
        return render_embed(value, options)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return rich_html(value)
    if isinstance(value, list):
        return _UNION_SEPARATOR.join(_cell_inner(item, col, options) for item in value)
    if isinstance(value, dict):
        return _nested_html(value, col, options)
    return _esc(value)


# ── Glyphs — icons and emoji (§10.7) ───────────────────────────────────────


def _glyph_spec(col: Column) -> tuple[str, str] | None:
    """``(concept, fixed_name)`` when the column renders as a glyph.

    ``@ui.icon(name=check)`` renders one glyph for the whole column;
    ``@ui.icon`` without ``name=`` reads the cell — the catalog-style binding
    every other per-value annotation uses.  ``@ui.glyph`` accepts either
    provider (icon first, emoji second).
    """
    for concept in ("ui.icon", "ui.emoji", "ui.glyph"):
        annotation = col.annotation(concept)
        if annotation is not None:
            return concept, annotation.arg("name") or ""
    return None


def render_icon(icon: Icon, label: str | None = None) -> str:
    """An icon as inline SVG: 1em box, ``currentColor``, accessible name."""
    name = label or icon.title or icon.name
    return (
        '<svg class="mdty-icon" viewBox="0 0 24 24" width="1em" height="1em" '
        'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
        f'stroke-linejoin="round" role="img" aria-label="{_attr(name)}">{icon.svg}</svg>'
    )


def render_emoji(emoji: Emoji, label: str | None = None) -> str:
    """An emoji as a labelled character, so it reads aloud as what it means."""
    name = label or emoji.title or emoji.name
    return f'<span class="mdty-emoji" role="img" aria-label="{_attr(name)}">{_esc(emoji.char)}</span>'


def render_glyph(concept: str, name: str, options: ConvertOptions) -> str:
    """Resolve a glyph name through the providers, degrading to its name.

    An unresolved glyph is not an error — the document still renders, the
    name shows as text (``class="glyph-missing"``) and validation warns.
    """
    resources = options.resources
    if concept == "ui.icon":
        icon = resources.icon(name) if resources else None
        if icon is not None:
            return render_icon(icon)
    else:
        emoji = resources.emoji(name) if resources else None
        if emoji is not None:
            return render_emoji(emoji)
    return (
        f'<span class="glyph-missing" title="no provider for {_attr(concept)} {_attr(name)}">'
        f"{_esc(name)}</span>"
    )


def render_glyph_any(name: str, options: ConvertOptions) -> str:
    """A component glyph: the icon registry first, emoji second, name last."""
    resources = options.resources
    icon = resources.icon(name) if resources else None
    if icon is not None:
        return render_icon(icon)
    emoji = resources.emoji(name) if resources else None
    if emoji is not None:
        return render_emoji(emoji)
    return f'<span class="glyph-missing" title="no provider for glyph {_attr(name)}">{_esc(name)}</span>'


def _join_rich(lines: list[str]) -> str:
    return " ".join(rich_html(line) for line in lines)


def _is_empty(value: object) -> bool:
    return any(value is sentinel for sentinel in _EMPTY)


def _esc(value: object) -> str:
    return _html.escape(str(value))


def _attr(value: object) -> str:
    return _html.escape(str(value), quote=True)


def _slug(name: str) -> str:
    return slug_key(name) or "dataset"


# ---------------------------------------------------------------------------
# Public surface — what other targets compose with (§10.9)
# ---------------------------------------------------------------------------

#: The document title, a cell as HTML, a dataset's table, and the escapes:
#: what another target (the reveal deck, the chart blocks) composes with.
document_title = _document_title
render_cell = _cell_html
escape_text = _esc
escape_attr = _attr
category_label = cell_text


# ---------------------------------------------------------------------------
# Stylesheet
# ---------------------------------------------------------------------------

_STYLES = """
:root{--mdty-cols:2}
*{box-sizing:border-box}
html{background:var(--mdty-bg)}
body{font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--mdty-text);
     background:var(--mdty-bg);margin:2rem auto;padding:0 1rem}
::selection{background:var(--mdty-accent);color:var(--mdty-accent-text)}
h1{font-size:1.25rem;margin:0 0 .25rem}
h2{font-size:1.05rem;margin:1.6rem 0 .4rem}
h3{font-size:.95rem;margin:1rem 0 .4rem}
a{color:var(--mdty-accent)}
p.legend{font-size:.85rem;color:var(--mdty-muted);margin:.25rem 0 .75rem}
p.source{font-size:.78rem;color:var(--mdty-muted);margin:.2rem 0 .6rem}
.legend-bar{display:flex;gap:1rem;flex-wrap:wrap;font-size:.8rem;color:var(--mdty-muted);margin:.4rem 0 .6rem}
.swatch{display:inline-block;width:.7em;height:.7em;border-radius:50%;margin-right:.35em;vertical-align:-1px;
        border:1px solid var(--mdty-border)}
.swatch.square{border-radius:1px}
.mdty-avatar-cell{display:inline-flex;align-items:center;gap:.5em;vertical-align:middle;max-width:100%}
.mdty-avatar{position:relative;--mdty-avatar-size:24px;flex:none;display:inline-block;overflow:hidden;
  width:var(--mdty-avatar-size);height:var(--mdty-avatar-size);border:1px solid var(--mdty-border);
  background:var(--mdty-panel) center/cover no-repeat}
.mdty-avatar-photo{position:absolute;inset:0;background-size:cover;background-position:center}
.mdty-avatar-circle{border-radius:50%}
.mdty-avatar-rounded{border-radius:22%}
.mdty-avatar img,.mdty-avatar object{display:block;width:100%;height:100%;object-fit:cover}
.mdty-avatar-name{min-width:0;overflow:hidden;text-overflow:ellipsis}
table{border-collapse:collapse;width:100%}
th,td{padding:0 .4rem;text-align:center;border-bottom:1px solid var(--mdty-border);
      white-space:nowrap;overflow:hidden;text-overflow:ellipsis;height:2rem}
th{font-size:.7rem;letter-spacing:.04em;text-transform:uppercase;color:var(--mdty-muted);
   border-bottom:2px solid var(--mdty-border);height:1.8rem}
tr.quiet td{color:var(--mdty-border);font-weight:500}
td.check{font-weight:700;color:var(--mdty-accent)}
td.check.positive{color:var(--mdty-positive)}
td.check.muted{color:var(--mdty-muted)}
td.group{font-weight:600}
.badge{display:inline-block;min-width:1.1em;padding:0 .3em;border-radius:.6em;background:var(--mdty-panel);
       color:var(--mdty-accent);font-size:.7rem;margin-left:.15rem;vertical-align:1px}
tr.detail td{padding:0}
summary{cursor:pointer;font-size:.85rem;color:var(--mdty-accent);padding:.25rem .4rem}
table.sub td{height:1.7rem;font-size:.9rem;border-bottom:0}
p.event{font-size:.86rem;color:var(--mdty-text);margin:.1rem 1rem .55rem 1.4rem;line-height:1.35;
        white-space:normal;text-align:left}
p.event strong{color:var(--mdty-text)}
figure.timeline{margin:.6rem 0 1rem}
figure.timeline svg{width:100%;height:auto;display:block}
figure.embed{margin:.6rem 0 1rem}
figure.embed img{max-width:100%;height:auto;display:block}
figure.embed pre{background:var(--mdty-code);border:1px solid var(--mdty-border);border-radius:4px;
                 padding:.5rem .6rem;overflow:auto;font-size:.85rem;margin:0}
figure.embed.svg svg{max-width:100%;height:auto;display:block}
figure.embed figcaption{margin-top:.2rem}
td figure.embed,td figure.embed.svg{margin:0;display:inline-block;vertical-align:middle}
.embed-note{font-size:.8rem;color:var(--mdty-muted);margin:.4rem 0 .8rem}
.embed-note.warning{color:var(--mdty-warning)}
.embed-note.error{color:var(--mdty-danger)}
.lane{stroke:var(--mdty-border)}
.tick{stroke:var(--mdty-border)}
svg text{fill:var(--mdty-muted);font-size:11px}
.marker{cursor:pointer;stroke:var(--mdty-bg);stroke-width:1.5}
figcaption{font-size:.78rem;color:var(--mdty-muted);margin-top:.3rem}
footer{font-size:.78rem;color:var(--mdty-muted);margin-top:1rem}
code{font-size:.92em;background:var(--mdty-code);border-radius:3px;padding:.05em .25em}
.mdty-icon{vertical-align:-.125em}
.mdty-emoji{font-style:normal}
.glyph-missing{color:var(--mdty-muted);border-bottom:1px dotted var(--mdty-muted)}
.nested{display:inline-flex;flex-wrap:wrap;column-gap:.75em;row-gap:.1em;text-align:left;
        white-space:normal}
.nested .pair{white-space:nowrap}
.nested .key{color:var(--mdty-muted);font-size:.85em;font-style:normal;margin-right:.25em}
.mdty-cards{display:grid;grid-template-columns:repeat(var(--mdty-cols),minmax(0,1fr));
            gap:.75rem;margin:.8rem 0 1.2rem}
.card{display:flex;flex-direction:column;gap:.3rem;padding:.7rem .8rem;border-radius:8px;
      background:var(--mdty-panel);border:1px solid var(--mdty-border);color:inherit;
      text-decoration:none}
a.card:hover{border-color:var(--mdty-accent)}
.card-icon{font-size:1.15rem;color:var(--mdty-accent)}
.card-media img,.card-media svg{max-width:100%;height:auto;display:block}
.card-title{font-weight:600}
.card-body{font-size:.88rem;color:var(--mdty-muted)}
.mdty-panes{margin:.8rem 0 1.2rem;border:1px solid var(--mdty-border);border-radius:8px;overflow:hidden}
.mdty-panes>h3{margin:.6rem .8rem .2rem}
.pane{border-top:1px solid var(--mdty-border)}
.pane:first-of-type{border-top:0}
.pane>summary{background:var(--mdty-panel);font-weight:500}
.pane-body{padding:.5rem .8rem .7rem}
.pane-icon{margin-right:.35em}
.pane-hint{font-size:.82rem;color:var(--mdty-info);margin:.2rem 0}
figure.mdty-chart{margin:.8rem 0 1.2rem}
figure.mdty-chart svg{width:100%;height:auto;display:block}
h3.chart-title{font-size:.95rem;margin:.4rem 0 .3rem}
svg.chart .grid{stroke:var(--mdty-border);stroke-width:1}
svg.chart .axis-line{stroke:var(--mdty-border);stroke-width:1.5}
svg.chart text.tick{fill:var(--mdty-muted);font-size:11px}
svg.chart text.axis{fill:var(--mdty-text);font-size:11px}
.chart-legend{margin:.3rem 0 .5rem}
@media (max-width:640px){.mdty-cards{grid-template-columns:1fr}}
"""
