"""Built-in concept catalog — the known vocabulary, grouped in packs.

Every entry is an indexed :class:`~bdutils_mdtyparse.vocabulary.concepts.Concept`.
Domains:

``core``
    The protocol's own primitives (structure, scalars, modifiers, sentinels,
    annotations, rich text).
``html``
    Semantic HTML the converters may emit.
``css``
    Basic presentational properties (colour, type, spacing, layout).
``ui``
    Controls/widgets a rendered document can carry (checks, badges, legend,
    expander, timeline, tooltip…).
``ux``
    Interaction conventions a view follows (progressive disclosure, stable
    layout, deterministic order…).

Markup conventions are design-level: they document intent and are checked for
typos by validation, but a renderer MAY implement only the subset it needs.
"""

from .concepts import ColumnRole, Concept, ConceptStatus, Param, ParamKind
from .resources import COLOR_TOKENS

_STABLE = ConceptStatus.STABLE


def _c(
    concept_id: str,
    title: str,
    summary: str,
    *,
    parents: tuple[str, ...] = (),
    see_also: tuple[str, ...] = (),
    params: tuple[Param, ...] = (),
    status: ConceptStatus = _STABLE,
    role: ColumnRole | None = None,
) -> Concept:
    return Concept(
        id=concept_id,
        title=title,
        summary=summary,
        status=status,
        parents=parents,
        see_also=see_also,
        params=params,
        role=role,
    )


# ---------------------------------------------------------------------------
# core — the protocol's own primitives
# ---------------------------------------------------------------------------

CORE_CONCEPTS: tuple[Concept, ...] = (
    _c("core.document", "Document", "An ordered sequence of datasets — the top-level `.mdty` unit."),
    _c("core.dataset", "Dataset", "One `# Name` block: columns, rows, description lines, metadata."),
    _c(
        "core.metadata",
        "Metadata block",
        "The `> key: value` (or frontmatter) block that starts the file; carries format/version.",
    ),
    _c(
        "core.metadata.format",
        "format key",
        "Enum-constrained file-format key: `mdty` | `mdtyped` | `tmd`.",
        parents=("core.metadata",),
    ),
    _c(
        "core.metadata.version",
        "version key",
        "Enum-constrained spec-version key: `1.0` | `1.0.0`.",
        parents=("core.metadata",),
    ),
    _c("core.header-row", "Header row", "The `| name: type | … |` row — a dataset's schema."),
    _c("core.separator-row", "Separator row", "The Markdown `|---|` row; dashes carry no meaning."),
    _c("core.data-row", "Data row", "One record — one cell per column."),
    _c("core.column", "Column", "A named, typed field: `name: type`."),
    _c("core.scalar", "Scalar type", "One of the eleven primitive value types.", see_also=("core.modifier",)),
    _c(
        "core.scalar.str",
        "String",
        "UTF-8 text; may carry the rich-text inline subset.",
        parents=("core.scalar",),
    ),
    _c("core.scalar.int", "Integer", "64-bit integer.", parents=("core.scalar",)),
    _c("core.scalar.float", "Float", "IEEE-754 double.", parents=("core.scalar",)),
    _c(
        "core.scalar.bool",
        "Boolean",
        "`true` / `false` — the natural type for check columns.",
        parents=("core.scalar",),
    ),
    _c("core.scalar.date", "Date", "ISO-8601 date.", parents=("core.scalar",)),
    _c("core.scalar.datetime", "Datetime", "ISO-8601 datetime.", parents=("core.scalar",)),
    _c("core.scalar.time", "Time", "ISO-8601 time.", parents=("core.scalar",)),
    _c("core.scalar.uuid", "UUID", "UUID literal.", parents=("core.scalar",)),
    _c("core.scalar.url", "URL", "Absolute URL.", parents=("core.scalar",)),
    _c("core.scalar.email", "Email", "Email address.", parents=("core.scalar",)),
    _c("core.scalar.json", "JSON", "Arbitrary JSON value.", parents=("core.scalar",)),
    _c(
        "core.modifier",
        "Type modifier",
        'Postfix clauses refining a scalar: `?`, `[]`, `enum(…)`, `= v`, `[…]`, `"…"`, `->`.',
    ),
    _c(
        "core.modifier.optional",
        "Optional",
        "`T?` — the value may be `null` or empty.",
        parents=("core.modifier",),
    ),
    _c("core.modifier.array", "Array", "`T[]` — comma-separated list of `T`.", parents=("core.modifier",)),
    _c(
        "core.modifier.enum",
        "Enum",
        "`enum(a|b|c)` — one of the listed literals.",
        parents=("core.modifier",),
    ),
    _c(
        "core.modifier.default",
        "Default",
        "`T = v` — used only when the cell is empty.",
        parents=("core.modifier",),
    ),
    _c(
        "core.modifier.range",
        "Range",
        "`T [min..max]` — inclusive numeric bounds.",
        parents=("core.modifier",),
    ),
    _c("core.modifier.regex", "Regex", "`T [pattern]` — must match.", parents=("core.modifier",)),
    _c(
        "core.modifier.description",
        "Description",
        '`T "text"` — human label, also the column heading.',
        parents=("core.modifier",),
    ),
    _c(
        "core.modifier.foreign-key",
        "Foreign key",
        "`-> Table.column` — referential-integrity link.",
        parents=("core.modifier",),
    ),
    _c(
        "core.sentinel", "Sentinel", "Literals that carry meaning beyond the data.", see_also=("core.scalar",)
    ),
    _c("core.sentinel.null", "null", "Known absent — the value does not exist.", parents=("core.sentinel",)),
    _c(
        "core.sentinel.missing",
        "MISSING",
        "Not provided — the cell was left empty.",
        parents=("core.sentinel",),
    ),
    _c("core.sentinel.unknown", "UNKNOWN", "The value exists but is not known.", parents=("core.sentinel",)),
    _c("core.sentinel.na", "N/A", "Not applicable to this row.", parents=("core.sentinel",)),
    _c(
        "core.sentinel.nan",
        "nan",
        "Not a number — a float value, not a sentinel.",
        parents=("core.sentinel",),
    ),
    _c(
        "core.annotation",
        "Annotation",
        "`@domain.name(k=v, …)` — attaches a taxonomy concept to a dataset or column.",
        see_also=("core.extension",),
    ),
    _c(
        "core.rich-text",
        "Rich text cell",
        "Inline Markdown subset allowed in `str` cells: `*em*`, `**strong**`, `` `code` ``, `[text](url)`.",
    ),
    _c("core.escape", "Cell escaping", "`\\|`, `\\\\`, `` \\` ``, `\\n` inside table cells."),
    _c("core.multiline-cell", "Multi-line cell", "A backtick-wrapped cell may span lines; newlines survive."),
    _c("core.inline-object", "Inline object", "`{city: str, zip: str}` — a nested object in one cell."),
    _c("core.dot-path", "Dot-path column", "`address.city: str` — tabular nesting as separate columns."),
    _c(
        "core.extension",
        "Extension surface",
        "Additive forward-compatible growth: unknown metadata keys, unknown concepts, plugins.",
        see_also=("core.annotation",),
    ),
)


# ---------------------------------------------------------------------------
# html — semantic structure a converter may emit
# ---------------------------------------------------------------------------

HTML_CONCEPTS: tuple[Concept, ...] = (
    _c("html.document", "HTML document", "A standalone page: doctype + html/head/body."),
    _c("html.head", "Head", "Document head: title, meta, styles.", parents=("html.document",)),
    _c("html.meta", "Meta tag", "Document metadata: charset, viewport, description.", parents=("html.head",)),
    _c("html.title", "Title", "The page title (`<title>`) and top-level heading.", parents=("html.head",)),
    _c(
        "html.style",
        "Stylesheet",
        "Inline `<style>` block carrying the css.* concepts.",
        parents=("html.head",),
    ),
    _c("html.body", "Body", "The document body — content flow.", parents=("html.document",)),
    _c("html.heading", "Heading", "Sectioning text (page title, dataset names).", parents=("html.body",)),
    _c(
        "html.paragraph",
        "Paragraph",
        "A block of prose: descriptions, legends, notes.",
        parents=("html.body",),
    ),
    _c("html.section", "Section", "A thematic grouping — one per dataset.", parents=("html.body",)),
    _c("html.emphasis", "Emphasis", "`*em*` — stress emphasis.", parents=("html.paragraph",)),
    _c("html.strong", "Strong", "`**strong**` — importance; event titles.", parents=("html.paragraph",)),
    _c("html.code", "Code", "`` `code` `` — an identifier taken from the data.", parents=("html.paragraph",)),
    _c(
        "html.link",
        "Link",
        "`[text](url)` — a reference; only safe schemes are emitted.",
        parents=("html.paragraph",),
    ),
    _c("html.list.unordered", "Unordered list", "A bullet list of sources/notes.", parents=("html.body",)),
    _c("html.list.ordered", "Ordered list", "A numbered list.", parents=("html.body",)),
    _c("html.list.item", "List item", "One entry of a list.", parents=("html.body",)),
    _c("html.table", "Table", "The tabular view of a dataset.", parents=("html.body",)),
    _c("html.table.head", "Table head", "Header row(s) of a table.", parents=("html.table",)),
    _c("html.table.body", "Table body", "Data rows of a table.", parents=("html.table",)),
    _c(
        "html.table.row",
        "Table row",
        "One row: a group, a sub-row, or a quiet year.",
        parents=("html.table.body",),
    ),
    _c("html.table.header-cell", "Header cell", "A `<th>` — a column label.", parents=("html.table.head",)),
    _c("html.table.cell", "Cell", "A `<td>` — one value.", parents=("html.table.row",)),
    _c("html.caption", "Caption", "Description text attached to a table.", parents=("html.table",)),
    _c(
        "html.details",
        "Details",
        "`<details>` — progressive disclosure without script.",
        parents=("html.body",),
    ),
    _c("html.summary", "Summary", "The always-visible label of a `<details>`.", parents=("html.details",)),
    _c("html.figure", "Figure", "A self-contained illustration — the timeline.", parents=("html.body",)),
    _c("html.figcaption", "Figcaption", "The caption of a figure.", parents=("html.figure",)),
    _c("html.svg", "SVG", "Inline vector graphics for the timeline.", parents=("html.figure",)),
    _c("html.attribute.title", "title attribute", "Native hover text — the no-script tooltip primitive."),
    _c("html.escape", "Escaping", "Text and attribute values are HTML-escaped on output."),
)


# ---------------------------------------------------------------------------
# css — basic presentational properties
# ---------------------------------------------------------------------------

CSS_CONCEPTS: tuple[Concept, ...] = (
    _c(
        "css.color",
        "Colour",
        "Foreground/accent colour, including per-value colours on an enum column.",
        params=(
            Param(
                "value",
                ParamKind.STR,
                "The column value the colour applies to; omit it to colour each cell by the token it names",
            ),
            Param("color", ParamKind.STR, "CSS colour literal applied to that value"),
            Param(
                "token",
                ParamKind.ENUM,
                "Theme colour token instead of a literal — resolves to var(--mdty-<token>)",
                choices=COLOR_TOKENS,
            ),
        ),
    ),
    _c("css.background", "Background", "Fill colour of a surface: rows, chips, labels."),
    _c("css.typography.family", "Font family", "The page's font stack."),
    _c("css.typography.size", "Font size", "Type scale for headings, cells, captions."),
    _c("css.typography.weight", "Font weight", "Weight of group labels, markers, legends."),
    _c("css.typography.letter-spacing", "Letter spacing", "Tracking of small labels (column headers)."),
    _c("css.typography.case", "Text case", "`text-transform` for labels — e.g. uppercase headers."),
    _c("css.typography.line-height", "Line height", "Leading for prose vs. dense table rows."),
    _c("css.spacing.padding", "Padding", "Inner spacing of cells, chips and blocks."),
    _c("css.spacing.margin", "Margin", "Outer spacing between blocks."),
    _c("css.spacing.gap", "Gap", "Space between flex/grid items — legend items, lanes."),
    _c("css.border", "Border", "Hairline rules separating rows and sections."),
    _c("css.border.radius", "Border radius", "Rounded corners — badges, markers, chips."),
    _c("css.layout.flow", "Document flow", "Normal block flow with a readable max width."),
    _c("css.layout.flex", "Flexbox", "One-dimensional layout: toolbars, legends, lane rows."),
    _c("css.layout.grid", "Grid", "Two-dimensional layout: the table grid."),
    _c("css.sizing.width", "Width", "Fixed or proportional widths (year/arch columns)."),
    _c("css.sizing.height", "Height", "Reserved heights that keep rows from shifting."),
    _c("css.alignment.text", "Text alignment", "Horizontal alignment of column content."),
    _c("css.overflow.ellipsis", "Ellipsis overflow", "`nowrap` + ellipsis for long cell text."),
    _c("css.position.sticky", "Sticky header", "Header stays visible in long tables."),
    _c("css.cursor.pointer", "Pointer cursor", "Interactive rows and markers advertise clickability."),
    _c("css.responsive.media-query", "Media query", "Narrow-screen adjustments: wrap, smaller type."),
)


# ---------------------------------------------------------------------------
# ui — controls/widgets a rendered document can carry
# ---------------------------------------------------------------------------

#: Properties of the built-in ``timeline`` block — the same Param vocabulary
#: annotations use, declared once and reused by the block type (§10).
TIMELINE_PROPERTIES: tuple[Param, ...] = (
    Param("x", ParamKind.COLUMN, "Column providing the timeline position", required=True),
    Param("marker", ParamKind.COLUMN, "Column whose value selects marker colour/shape"),
    Param(
        "lanes",
        ParamKind.COLUMN,
        "Comma-separated bool check columns; default: all @ui.check columns",
        role=ColumnRole.BOOL,
    ),
)

#: Properties of the built-in ``cards`` block (§10.8) — every property but
#: ``columns``/``heading`` names a column, so one card is one row.
CARDS_PROPERTIES: tuple[Param, ...] = (
    Param("title", ParamKind.COLUMN, "Column providing each card's heading", required=True),
    Param("body", ParamKind.COLUMN, "Column with the card's body text"),
    Param(
        "media",
        ParamKind.COLUMN,
        "Column holding an embed (image/svg) shown above the title",
        role=ColumnRole.EMBED,
    ),
    Param(
        "icon",
        ParamKind.COLUMN,
        "Column holding an icon name or emoji shortcode",
        role=ColumnRole.GLYPH,
    ),
    Param("href", ParamKind.COLUMN, "Column holding a URL the card links to"),
    Param("heading", ParamKind.STR, "Literal heading printed above the grid"),
    Param("columns", ParamKind.INT, "Grid width 1-6 (literal, default 3)"),
)

#: Properties of the built-in ``panes`` block (§10.8).
PANES_PROPERTIES: tuple[Param, ...] = (
    Param("title", ParamKind.COLUMN, "Column providing each pane's label", required=True),
    Param("body", ParamKind.COLUMN, "Column with the pane's body"),
    Param(
        "icon",
        ParamKind.COLUMN,
        "Column holding an icon name or emoji shortcode",
        role=ColumnRole.GLYPH,
    ),
    Param("src", ParamKind.COLUMN, "Column holding a URL htmx fetches when the pane first opens"),
    Param("heading", ParamKind.STR, "Literal heading printed above the panes"),
)

#: Properties of the built-in ``slides`` block (§10.9) — one slide per row.
SLIDES_PROPERTIES: tuple[Param, ...] = (
    Param("title", ParamKind.COLUMN, "Column providing each slide's heading", required=True),
    Param("body", ParamKind.COLUMN, "Column with the slide's body"),
    Param("notes", ParamKind.COLUMN, "Column with speaker notes (hidden until the presenter view)"),
    Param(
        "fragment",
        ParamKind.COLUMN,
        "Bool column: reveal the slide's body one step at a time",
        role=ColumnRole.BOOL,
    ),
)

#: Properties of the built-in chart blocks (§10.11) — shared by ``chart-bar``,
#: ``chart-line`` and ``chart-donut``, so a chart type is a *block type*.
CHART_PROPERTIES: tuple[Param, ...] = (
    Param("x", ParamKind.COLUMN, "Column providing the categories (axis labels)", required=True),
    Param(
        "y",
        ParamKind.COLUMN,
        "Numeric column to plot — comma-separated names give several series",
        required=True,
        role=ColumnRole.NUMERIC,
    ),
    Param("title", ParamKind.STR, "Literal heading printed above the chart"),
)

UI_CONCEPTS: tuple[Concept, ...] = (
    _c(
        "ui.table",
        "Table view",
        "The exact, scannable tabular view of a dataset.",
        params=(
            Param(
                "group",
                ParamKind.COLUMN,
                "Column whose distinct values become the visible rows",
                required=True,
            ),
            Param(
                "rollup",
                ParamKind.ENUM,
                "How a group row aggregates its members",
                choices=("union", "first", "last"),
                default="union",
            ),
        ),
    ),
    _c("ui.table.group", "Grouped rows", "One rendered row per distinct group value.", parents=("ui.table",)),
    _c(
        "ui.table.rollup",
        "Rollup cells",
        "A group cell shows the union of its members' values — a change is never hidden.",
        parents=("ui.table",),
    ),
    _c(
        "ui.table.quiet",
        "Quiet rows",
        "Groups with no members still render, muted and empty.",
        parents=("ui.table",),
    ),
    _c(
        "ui.table.sub-row",
        "Sub-rows",
        "Member rows of a group, revealed by the group's expander.",
        parents=("ui.table",),
    ),
    _c(
        "ui.check",
        "Check marker",
        "Render a boolean column as a presence marker instead of true/false.",
        role=ColumnRole.BOOL,
        params=(
            Param("glyph", ParamKind.STR, "Marker glyph", default="\u2713"),
            Param(
                "tone",
                ParamKind.ENUM,
                "Colour role of the marker",
                choices=("accent", "positive", "muted"),
                default="accent",
            ),
        ),
    ),
    _c(
        "ui.badge",
        "Count badge",
        "A chip on a group row counting how many members it contains.",
        params=(Param("label", ParamKind.STR, "Optional accessible label"),),
    ),
    _c("ui.legend", "Legend", "A key mapping colours/shapes to values (attached to a column)."),
    _c("ui.expander", "Expander", "A disclosure control toggling a group's detail."),
    _c("ui.view-switch", "View switch", "Alternate views of one dataset (table \u21c4 timeline)."),
    _c(
        "ui.timeline",
        "Timeline",
        "A lane-per-feature chart plotting events at their x value — the built-in `timeline` block.",
        params=TIMELINE_PROPERTIES,
    ),
    _c(
        "ui.timeline.lane",
        "Lane",
        "One feature lane; markers appear where that feature changed.",
        parents=("ui.timeline",),
    ),
    _c(
        "ui.timeline.marker",
        "Marker",
        "A shape at (x, lane) — one change; hover for detail.",
        parents=("ui.timeline",),
    ),
    _c("ui.timeline.axis", "Axis", "Value ticks labelling the timeline's x axis.", parents=("ui.timeline",)),
    _c(
        "ui.tooltip",
        "Tooltip",
        "Detail on hover/tap; rendered as the native `title` attribute (no script).",
    ),
    _c(
        "ui.label",
        "Value label",
        "Display label for a column value (`arm` → `Arm`).",
        params=(
            Param("value", ParamKind.STR, "Raw column value", required=True),
            Param("label", ParamKind.STR, "Label to display in its place", required=True),
        ),
    ),
    _c(
        "ui.marker",
        "Marker shape",
        "Shape (and default colour) used for a marker value.",
        params=(
            Param("value", ParamKind.STR, "Raw column value", required=True),
            Param(
                "shape",
                ParamKind.ENUM,
                "Marker shape",
                choices=("circle", "square", "diamond", "triangle"),
                default="circle",
            ),
        ),
    ),
    _c(
        "ui.details",
        "Row details",
        "Per-row detail lines revealed by the expander.",
        params=(
            Param("summary", ParamKind.COLUMN, "Column used as the summary line", required=True),
            Param("body", ParamKind.COLUMN, "Column used as the detail body", required=True),
        ),
    ),
    _c(
        "ui.icon",
        "Icon",
        "A vector glyph by name, from the icon providers (§10.7).",
        params=(
            Param("name", ParamKind.STR, "Icon name — omit to read the icon name from the cell"),
            Param("label", ParamKind.STR, "Accessible label when the name alone is cryptic"),
        ),
    ),
    _c(
        "ui.emoji",
        "Emoji",
        "A Unicode emoji by shortcode (`rocket`, `+1`), providers first (§10.7).",
        params=(
            Param("name", ParamKind.STR, "Shortcode — omit to read it from the cell"),
            Param("label", ParamKind.STR, "Accessible label when the shortcode alone is cryptic"),
        ),
    ),
    _c(
        "ui.glyph",
        "Glyph",
        "A named glyph from any provider: icon first, emoji second (§10.7).",
        params=(
            Param("name", ParamKind.STR, "Icon name or emoji shortcode — omit to read it from the cell"),
            Param("label", ParamKind.STR, "Accessible label when the name alone is cryptic"),
        ),
    ),
    _c(
        "ui.cards",
        "Cards",
        "A grid of cards, one per row — the built-in `cards` block (§10.8).",
        params=CARDS_PROPERTIES,
    ),
    _c(
        "ui.panes",
        "Panes",
        "Disclosure panes, one per row — the built-in `panes` block (§10.8).",
        params=PANES_PROPERTIES,
    ),
    _c(
        "ui.layout",
        "Layout",
        "How wide a section is and how its children arrange — a layout provider (§10.10).",
        params=(
            Param("mode", ParamKind.STR, "Layout id (`narrow`, `wide`, `full`, `grid`, `flex`, …)"),
            Param("columns", ParamKind.INT, "Grid/flex column count, 1-6 (literals)"),
        ),
    ),
)


CHART_CONCEPTS: tuple[Concept, ...] = (
    _c(
        "ui.chart",
        "Chart",
        "A graph of a dataset's columns — the built-in `chart-*` blocks (§10.11).",
        params=CHART_PROPERTIES,
    ),
    _c(
        "ui.chart.bar",
        "Bar chart",
        "One bar per category (grouped per series) at its value.",
        parents=("ui.chart",),
    ),
    _c(
        "ui.chart.line",
        "Line chart",
        "One line per series through the category positions, points marked.",
        parents=("ui.chart",),
    ),
    _c(
        "ui.chart.donut",
        "Donut chart",
        "Proportional arcs for one series, with a legend of shares.",
        parents=("ui.chart",),
    ),
    _c(
        "ui.chart.axis",
        "Axes",
        "Value ticks with gridlines, category labels under the plot.",
        parents=("ui.chart",),
    ),
    _c(
        "ui.chart.legend",
        "Chart legend",
        "Series key, using the same theme tokens the marks are drawn in.",
        parents=("ui.chart",),
    ),
)


# ---------------------------------------------------------------------------
# ux — interaction conventions a view follows
# ---------------------------------------------------------------------------

UX_CONCEPTS: tuple[Concept, ...] = (
    _c(
        "ux.progressive-disclosure",
        "Progressive disclosure",
        "Detail stays collapsed until asked for; the summary stays scannable.",
        see_also=("html.details", "ui.expander"),
    ),
    _c(
        "ux.detail-on-demand",
        "Detail on demand",
        "Per-event detail lives behind the expander, never in the rollup row.",
    ),
    _c(
        "ux.rollup-union",
        "Union rollup",
        "A group shows the union of its members, so aggregation never hides a change.",
    ),
    _c(
        "ux.blank-not-false",
        "Blank is not false",
        "An empty marker means 'nothing new here', not 'unsupported'.",
    ),
    _c(
        "ux.legend-first",
        "Legend first",
        "Orientation — keys and colours — appears before the data it explains.",
    ),
    _c(
        "ux.hover-affordance",
        "Hover affordance",
        "Interactive rows and markers signal it on hover (cursor, tint).",
    ),
    _c("ux.focus-visible", "Visible focus", "Every interactive control shows keyboard focus."),
    _c("ux.tap-to-pin", "Tap to pin", "Hover text also opens on tap; a second tap releases it."),
    _c(
        "ux.stable-layout",
        "Stable layout",
        "Rows keep their height across states; expansion does not shift the page.",
    ),
    _c("ux.empty-state", "Quiet empty state", "Groups with nothing new render as muted empties, not gaps."),
    _c(
        "ux.deterministic-order",
        "Deterministic order",
        "Rows and legends sort by key, so two renders — and diffs — agree.",
    ),
    _c("ux.quiet-emphasis", "Quiet emphasis", "Muted styling for rows with nothing new; the eye skips them."),
    _c("ux.two-views", "Two views", "The same data as an exact table and as a shape-revealing timeline."),
    _c(
        "ux.zero-script",
        "No script required",
        "Interaction uses native HTML (`details`, `title`) — no JavaScript.",
    ),
)


#: All built-in packs, in domain order.
BUILTIN_CONCEPTS: tuple[Concept, ...] = (
    CORE_CONCEPTS + HTML_CONCEPTS + CSS_CONCEPTS + UI_CONCEPTS + UX_CONCEPTS
)


__all__ = [
    "BUILTIN_CONCEPTS",
    "CARDS_PROPERTIES",
    "CHART_CONCEPTS",
    "CHART_PROPERTIES",
    "CORE_CONCEPTS",
    "CSS_CONCEPTS",
    "HTML_CONCEPTS",
    "PANES_PROPERTIES",
    "SLIDES_PROPERTIES",
    "TIMELINE_PROPERTIES",
    "UI_CONCEPTS",
    "UX_CONCEPTS",
]
