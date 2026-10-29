"""Chart primitives — scales, axes and marks for the chart blocks (§10.11).

Structured data in, SVG out.  The vocabulary is the protocol's:

* ``x`` names the **category** column (or a numeric axis);
* ``y`` names one or more numeric columns — one series each, comma-separated;
* the datum's tooltip is the native ``<title>`` element, like every other
  component here (no script);
* series colours are **theme tokens** (``accent``, ``info``, ``positive`` …),
  so a chart restyles with the document's theme.

A chart *type* is a block type: ``chart-bar``, ``chart-line`` and
``chart-donut`` are declared by ``mdty.charts``, and a plugin that wants a
different graph declares its own block and reuses these primitives — scales,
axis, legend — instead of drawing axes again.
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ...exceptions import MdtyConversionError
from ...language.models import Block, Dataset
from ...language.sentinels import MISSING, NA, UNKNOWN
from ...protocol import Support
from ...vocabulary.catalog import CHART_CONCEPTS, CHART_PROPERTIES
from ..base import BlockType, ConvertOptions, PluginInfo, SimplePlugin
from .html_render import category_label, escape_text

# ── Geometry (named — no magic numbers in the drawing code) ────────────────

CHART_WIDTH = 760
CHART_HEIGHT = 260
_TOP_GUTTER = 16
_BOTTOM_GUTTER = 34  # category labels
_LEFT_GUTTER = 56  # value labels
_RIGHT_GUTTER = 12
_BAR_GAP = 0.18  # share of a category slot left empty between groups
_RADIUS = 2
_DOT_RADIUS = 3.2
_TICK_COUNT = 4
_LABEL_MAX = 12  # characters before a category label is clipped
_LABEL_MIN = 4  # …but a crowded axis never clips below this
_LABEL_CHAR_PX = 6.6  # width of one axis-label character (the 11px sans the themes use), with a little air
_DONUT_THICKNESS = 26
_DONUT_RADIUS = 78
_DONUT_CIRCUMFERENCE = 2 * math.pi * _DONUT_RADIUS

#: Series colours are theme tokens, in this order: the first series is the
#: accent, the rest read as distinct roles rather than a rainbow.
SERIES_TOKENS: tuple[str, ...] = ("accent", "info", "positive", "warning", "danger", "muted")

_EMPTY = (MISSING, UNKNOWN, NA)

#: Callable resolving one token to a CSS colour reference.
ColorOf = Callable[[int], str]


def series_color(index: int) -> str:
    """The theme-token colour of series *index* (wraps for many series)."""
    token = SERIES_TOKENS[index % len(SERIES_TOKENS)]
    return f"var(--mdty-{token})"


# ── Data extraction ────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Series:
    """One numeric series: the column it came from, its label and its values."""

    column: str
    label: str
    values: list[float | None]

    def max_value(self) -> float:
        return max((value for value in self.values if value is not None), default=0.0)

    def total(self) -> float:
        return sum(value for value in self.values if value is not None)


@dataclass(frozen=True, slots=True)
class ChartData:
    """A chart request resolved against a dataset: categories and series."""

    categories: list[str]
    series: list[Series]
    numeric_x: bool = False

    @property
    def maximum(self) -> float:
        return max((series.max_value() for series in self.series), default=0.0)

    @property
    def minimum(self) -> float:
        return min(
            (value for series in self.series for value in series.values if value is not None),
            default=0.0,
        )


def chart_data(block: Block, ds: Dataset) -> ChartData:
    """Resolve a chart block's ``x``/``y`` properties against *ds*.

    Raises :class:`MdtyConversionError` when the block is not drawable
    (missing property, unknown column, no numeric column) — a conversion
    error, like the timeline's, not a validation warning.
    """
    x_name = block.properties.get("x")
    y_names = [name.strip() for name in (block.properties.get("y") or "").split(",") if name.strip()]
    if not x_name or not y_names:
        raise MdtyConversionError(f"{ds.name}: chart blocks require x=<column> and y=<column>[,<column>]")
    x_idx = ds.column_index(x_name)
    if x_idx is None:
        raise MdtyConversionError(f"{ds.name}: chart x={x_name!r} — no such column")
    categories = [category_label(ds.columns[x_idx], row[x_idx]) for row in ds.rows]
    series: list[Series] = []
    for name in y_names:
        idx = ds.column_index(name)
        if idx is None:
            raise MdtyConversionError(f"{ds.name}: chart y={name!r} — no such column")
        column = ds.columns[idx]
        if not any(_number(row[idx]) is not None for row in ds.rows):
            raise MdtyConversionError(f"{ds.name}: chart y={name!r} has no numeric values")
        series.append(
            Series(
                column=name,
                label=column.label,
                values=[_number(row[idx]) for row in ds.rows],
            )
        )
    return ChartData(categories=categories, series=series)


def _number(value: object) -> float | None:
    if value is None or any(value is sentinel for sentinel in _EMPTY):
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return None if math.isnan(number) else number
    return None


def format_number(value: float) -> str:
    """Compact number for axes, legends and tooltips.

    Integers keep thousands separators and no decimals; everything else
    keeps two decimals with trailing zeros stripped — so 99.97 stays 99.97
    instead of rounding to 100.0 (an axis that lies is worse than a long one).
    """
    if value == int(value):
        return f"{int(value):,}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


# ── Scales ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class ValueScale:
    """Linear map from value → y pixel, with the tick values along the way."""

    low: float
    high: float
    top: float
    bottom: float

    def y(self, value: float) -> float:
        span = self.high - self.low or 1.0
        ratio = (value - self.low) / span
        return self.bottom - ratio * (self.bottom - self.top)

    def ticks(self, count: int = _TICK_COUNT) -> list[float]:
        return _nice_ticks(self.low, self.high, count)


def value_scale(data: ChartData, *, zero_based: bool) -> ValueScale:
    """A scale covering the data — bar charts start at zero, lines may not."""
    low = min(0.0, data.minimum) if zero_based else data.minimum
    high = data.maximum
    if high == low:
        high = low + 1.0
    step = _nice_step(low, high, _TICK_COUNT)
    return ValueScale(
        low=math.floor(low / step) * step,
        high=math.ceil(high / step) * step,
        top=_TOP_GUTTER,
        bottom=CHART_HEIGHT - _BOTTOM_GUTTER,
    )


def band_x(count: int) -> Callable[[int], tuple[float, float]]:
    """Category band scale: index → (slot start, slot width) in pixels."""
    left = _LEFT_GUTTER
    width = CHART_WIDTH - _LEFT_GUTTER - _RIGHT_GUTTER
    slot = width / max(count, 1)

    def position(index: int) -> tuple[float, float]:
        return left + index * slot, slot

    return position


def _nice_step(low: float, high: float, count: int) -> float:
    raw = abs(high - low) / max(count, 1)
    if raw <= 0:
        return 1.0
    magnitude = 10 ** math.floor(math.log10(raw))
    for factor in (1, 2, 2.5, 5, 10):
        if raw <= factor * magnitude:
            return factor * magnitude
    return 10 * magnitude


def _nice_ticks(low: float, high: float, count: int) -> list[float]:
    step = _nice_step(low, high, count)
    first = math.ceil(low / step) * step
    ticks: list[float] = []
    value = first
    while value <= high + step / 1000 and len(ticks) <= count + 2:
        ticks.append(round(value, 6))
        value += step
    return ticks


# ── Marks ──────────────────────────────────────────────────────────────────


def frame(scale: ValueScale, categories: Sequence[str], shift: float = 0.0) -> list[str]:
    """Gridlines, value labels and category labels — the shared chart frame."""
    parts: list[str] = []
    for tick in scale.ticks():
        y = scale.y(tick)
        parts.append(
            f'<line class="grid" x1="{_LEFT_GUTTER}" y1="{y:.1f}" x2="{CHART_WIDTH - _RIGHT_GUTTER}" y2="{y:.1f}"/>'
        )
        parts.append(
            f'<text class="tick" x="{_LEFT_GUTTER - 6}" y="{y + 3.5:.1f}" text-anchor="end">'
            f"{escape_text(format_number(tick))}</text>"
        )
    position = band_x(len(categories))
    # A crowded axis clips harder, so neighbouring labels never print over each other (the full text stays in
    # the hover title); an uncrowded one keeps the plain `_LABEL_MAX` rule.
    limit = max(_LABEL_MIN, min(_LABEL_MAX, int(position(0)[1] / _LABEL_CHAR_PX)))
    for index, category in enumerate(categories):
        start, slot = position(index)
        centre = start + slot / 2 + shift
        label = category if len(category) <= limit else category[: limit - 1] + "…"
        parts.append(
            f'<text class="axis" x="{centre:.1f}" y="{CHART_HEIGHT - _BOTTOM_GUTTER + 16:.1f}" '
            f'text-anchor="middle"><title>{escape_text(category)}</title>{escape_text(label)}</text>'
        )
    parts.append(
        f'<line class="axis-line" x1="{_LEFT_GUTTER}" y1="{scale.bottom:.1f}" '
        f'x2="{CHART_WIDTH - _RIGHT_GUTTER}" y2="{scale.bottom:.1f}"/>'
    )
    return parts


def bars(data: ChartData, scale: ValueScale) -> list[str]:
    """Grouped bars: one group per category, one bar per series."""
    position = band_x(len(data.categories))
    series_count = max(len(data.series), 1)
    parts: list[str] = []
    for index in range(len(data.categories)):
        start, slot = position(index)
        usable = slot * (1 - _BAR_GAP)
        bar_width = usable / series_count
        for series_index, series in enumerate(data.series):
            value = series.values[index] if index < len(series.values) else None
            if value is None:
                continue
            y = scale.y(value)
            x = start + (slot - usable) / 2 + series_index * bar_width
            parts.append(
                f'<rect class="mark" x="{x:.1f}" y="{y:.1f}" width="{max(bar_width - 1, 1):.1f}" '
                f'height="{max(scale.bottom - y, 0):.1f}" rx="{_RADIUS}" style="fill:{series_color(series_index)}">'
                f"<title>{escape_text(f'{data.categories[index]} · {series.label}: {format_number(value)}')}</title>"
                "</rect>"
            )
    return parts


def lines(data: ChartData, scale: ValueScale) -> list[str]:
    """One polyline per series, with a dot per datum (and its tooltip)."""
    position = band_x(len(data.categories))
    parts: list[str] = []
    for series_index, series in enumerate(data.series):
        points: list[str] = []
        dots: list[str] = []
        for index, value in enumerate(series.values):
            if value is None:
                continue
            start, slot = position(index)
            x = start + slot / 2
            y = scale.y(value)
            points.append(f"{x:.1f},{y:.1f}")
            dots.append(
                f'<circle class="mark" cx="{x:.1f}" cy="{y:.1f}" r="{_DOT_RADIUS}" '
                f'style="fill:{series_color(series_index)}">'
                f"<title>{escape_text(f'{data.categories[index]} · {series.label}: {format_number(value)}')}</title>"
                "</circle>"
            )
        color = series_color(series_index)
        parts.append(
            f'<polyline class="mark" points="{" ".join(points)}" fill="none" '
            f'style="stroke:{color}" stroke-width="2"/>'
        )
        parts.extend(dots)
    return parts


def donut(data: ChartData) -> list[str]:
    """Proportional arcs for the first series, drawn as a dashed circle."""
    values = data.series[0].values if data.series else []
    total = sum(value for value in values if value is not None)
    centre = CHART_WIDTH / 2 - _RIGHT_GUTTER
    middle = _TOP_GUTTER + (CHART_HEIGHT - _TOP_GUTTER - _BOTTOM_GUTTER) / 2
    parts: list[str] = []
    if total <= 0:
        return parts
    offset = 0.0
    for index, value in enumerate(values):
        if value is None:
            continue
        share = value / total
        length = _DONUT_CIRCUMFERENCE * share
        parts.append(
            f'<circle class="mark donut" cx="{centre:.1f}" cy="{middle:.1f}" r="{_DONUT_RADIUS}" '
            f'fill="none" style="stroke:{series_color(index)}" stroke-width="{_DONUT_THICKNESS}" '
            f'stroke-dasharray="{length:.1f} {_DONUT_CIRCUMFERENCE - length:.1f}" '
            f'stroke-dashoffset="{-offset:.1f}">'
            f"<title>{escape_text(f'{data.categories[index]}: {format_number(value)} ({share:.0%})')}</title>"
            "</circle>"
        )
        offset += length
    return parts


def legend(labels: Sequence[str]) -> str:
    """Series key: a swatch per series, in the theme tokens the marks use."""
    return (
        '<div class="legend-bar chart-legend">'
        + "".join(
            f'<span class="legend-item"><i class="swatch" style="background:{series_color(index)}"></i>'
            f"{escape_text(label)}</span>"
            for index, label in enumerate(labels)
        )
        + "</div>"
    )


def chart_title(block: Block) -> str:
    """The literal ``title:`` heading, escaped (empty when there is none)."""
    heading = block.properties.get("title")
    return f'<h3 class="chart-title">{escape_text(heading)}</h3>' if heading else ""


def chart_svg(body: Sequence[str]) -> str:
    """Wrap marks in the SVG element every chart shares."""
    return (
        f'<svg class="chart" viewBox="0 0 {CHART_WIDTH} {CHART_HEIGHT}" role="img" '
        f'preserveAspectRatio="xMidYMid meet">{"".join(body)}</svg>'
    )


# ---------------------------------------------------------------------------
# The chart blocks (§10.11) — one renderer per chart type
# ---------------------------------------------------------------------------


def render_bar_chart(block: Block, ds: Dataset, options: ConvertOptions) -> str | None:
    """Grouped vertical bars — the workhorse for category comparisons."""
    data = chart_data(block, ds)
    scale = value_scale(data, zero_based=True)
    body = [*frame(scale, data.categories), *bars(data, scale)]
    return chart_figure(block, [chart_svg(body)], data.series, options)


def render_line_chart(block: Block, ds: Dataset, options: ConvertOptions) -> str | None:
    """One line per series — the shape of a trend across the categories."""
    data = chart_data(block, ds)
    scale = value_scale(data, zero_based=False)
    body = [*frame(scale, data.categories), *lines(data, scale)]
    return chart_figure(block, [chart_svg(body)], data.series, options)


def render_donut_chart(block: Block, ds: Dataset, options: ConvertOptions) -> str | None:
    """Proportional arcs for the first series, with shares in the legend."""
    data = chart_data(block, ds)
    body = donut(data)
    return chart_figure(block, [chart_svg(body)], data.series[:1], options, shares=data)


def chart_figure(
    block: Block,
    parts: list[str],
    series: Sequence[Series],
    options: ConvertOptions,
    *,
    shares: ChartData | None = None,
) -> str:
    """Title, plot and legend — the same figure shape for every chart type."""
    labels = _legend_labels(series, shares)
    return (
        '<figure class="mdty-chart">'
        + chart_title(block)
        + "".join(parts)
        + (legend(labels) if len(labels) > 1 else "")
        + "</figure>"
    )


def _legend_labels(series: Sequence[Series], shares: ChartData | None) -> list[str]:
    """Legend entries: series labels, or category shares for a donut."""
    if shares is not None and series:
        total = series[0].total()
        return [
            f"{category} — {format_number(value)} ({value / total:.0%})"
            if total > 0 and value is not None
            else category
            for category, value in zip(shares.categories, series[0].values, strict=True)
        ]
    return [item.label for item in series]


PLUGIN = SimplePlugin(
    info=PluginInfo(
        id="mdty.charts",
        title="Charts",
        summary="Bar, line and donut blocks that draw a dataset as SVG, in theme colours.",
        support=Support("1.0"),
    ),
    concepts=CHART_CONCEPTS,
    blocks=(
        BlockType(
            id="chart-bar",
            title="Bar chart",
            summary="Grouped bars: one bar per category, one group per series.",
            dsl="x (required), y (required, comma-separated for several series), title (literal)",
            properties=CHART_PROPERTIES,
            renderers={"html": render_bar_chart},
        ),
        BlockType(
            id="chart-line",
            title="Line chart",
            summary="One line per series through the category positions, points marked.",
            dsl="x (required), y (required, comma-separated for several series), title (literal)",
            properties=CHART_PROPERTIES,
            renderers={"html": render_line_chart},
        ),
        BlockType(
            id="chart-donut",
            title="Donut chart",
            summary="Proportional arcs for the first series, shares in the legend.",
            dsl="x (required), y (required; the first column is the share), title (literal)",
            properties=CHART_PROPERTIES,
            renderers={"html": render_donut_chart},
        ),
    ),
)


__all__ = [
    "CHART_HEIGHT",
    "CHART_WIDTH",
    "PLUGIN",
    "SERIES_TOKENS",
    "ChartData",
    "Series",
    "ValueScale",
    "band_x",
    "bars",
    "chart_data",
    "chart_svg",
    "donut",
    "format_number",
    "frame",
    "legend",
    "lines",
    "series_color",
    "value_scale",
]
