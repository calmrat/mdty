"""Tests for layouts (§10.10) and charts (§10.11)."""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from bdutils_mdtyparse import parse, validate
from bdutils_mdtyparse.exceptions import MdtyConversionError
from bdutils_mdtyparse.language.models import to_jsonable
from bdutils_mdtyparse.language.writer import write_document
from bdutils_mdtyparse.plugins import ConvertOptions, PluginRegistry, default_registry
from bdutils_mdtyparse.plugins.base import PluginInfo, SimplePlugin
from bdutils_mdtyparse.plugins.std import charts
from bdutils_mdtyparse.plugins.std.theme import LAYOUTS
from bdutils_mdtyparse.protocol import Support
from bdutils_mdtyparse.vocabulary.resources import DEFAULT_LAYOUT_ID, Layout

EXAMPLES = Path(__file__).parent.parent / "examples"

CHART_DOC = """\
# Revenue

| quarter: str | emea: float | amer: float |
|--------------|-------------|-------------|
| Q1 | 2.4 | 3.1 |
| Q2 | 2.9 | 3.4 |
| Q3 | 3.6 | 3.2 |

```chart-bar
x: quarter
y: emea, amer
title: Revenue
```
"""


def _html(text: str, **options: object) -> str:
    return default_registry().convert(parse(text), "html", options=ConvertOptions(**options))  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Layouts
# ---------------------------------------------------------------------------


def test_the_builtin_layouts_cover_the_configured_types():
    ids = [layout.id for layout in LAYOUTS]
    assert ids == ["narrow", "wide", "full", "grid", "flex"]
    assert LAYOUTS[0].id == DEFAULT_LAYOUT_ID
    for layout in LAYOUTS:
        assert layout.css.strip(), f"{layout.id} must contribute CSS"


def test_registry_indexes_layouts_and_refuses_duplicates():
    registry = default_registry()
    assert registry.layout("grid") is not None
    assert registry.layout_provider("grid") == "mdty.theme"
    asserting = PluginRegistry()
    asserting.register(
        SimplePlugin(
            info=PluginInfo(id="acme.layouts", title="Acme", support=Support("1.0")),
            layouts=(Layout(id="narrow", title="Narrow again"),),
        )
    )
    with pytest.raises(ValueError, match="already provided"):
        asserting.register(
            SimplePlugin(
                info=PluginInfo(id="acme.more", title="Acme more", support=Support("1.0")),
                layouts=(Layout(id="narrow", title="Third narrow"),),
            )
        )


def test_metadata_layout_selects_the_page_layout():
    html = _html("> layout: wide\n\n# T\n\n| a: int |\n|---|\n| 1 |\n")
    assert 'class="mdty-page mdty-layout-wide"' in html
    assert ".mdty-layout-wide{max-width:1150px;}" in html


def test_dataset_layout_applies_to_the_section_only():
    html = _html("# T\n\n> @ui.layout(mode=grid, columns=3)\n\n| a: int |\n|---|\n| 1 |\n")
    assert 'class="dataset mdty-layout-grid"' in html
    assert 'style="--mdty-cols:3"' in html
    assert "mdty-layout-grid{" in html  # the provider CSS travelled with it


def test_cli_layout_flag_wins_over_the_document(mdty_cli):
    path = EXAMPLES / "charts" / "kpi-dashboard.mdty"
    result = mdty_cli(["convert", str(path), "--to", "html", "--layout", "narrow"])
    assert result.exit_code == 0
    assert 'class="mdty-page mdty-layout-narrow"' in result.stdout


def test_unknown_layouts_warn_and_fall_back():
    document = parse(
        "> layout: nope\n\n# T\n\n> @ui.layout(mode=also-nope, columns=99)\n\n| a: int |\n|---|\n| 1 |\n"
    )
    messages = [issue.message for issue in validate(document)]
    assert any("unknown layout 'nope'" in message for message in messages)
    assert any("unknown layout mode 'also-nope'" in message for message in messages)
    assert any("columns '99' is out of range" in message for message in messages)
    html = _html("> layout: nope\n\n# T\n\n| a: int |\n|---|\n| 1 |\n")
    assert 'class="mdty-page mdty-layout-narrow"' in html  # documented fallback


def test_layout_metadata_round_trips():
    text = "> format: mdty\n> version: 1.0\n> layout: flex\n\n# T\n\n| a: int |\n|---|\n| 1 |\n"
    document = parse(text)
    assert write_document(document).count("> layout: flex") == 1
    assert to_jsonable(parse(write_document(document))) == to_jsonable(document)


def test_cli_layouts_listing(mdty_cli):
    listed = mdty_cli(["layouts", "list"])
    assert listed.exit_code == 0
    assert "grid" in listed.stdout and "narrow" in listed.stdout
    shown = mdty_cli(["layouts", "show", "flex"])
    assert shown.exit_code == 0 and "mdty-layout-flex" in shown.stdout
    assert "unknown layout" in mdty_cli(["layouts", "show", "nope"]).stdout


# ---------------------------------------------------------------------------
# Charts — data
# ---------------------------------------------------------------------------


def _chart_document():
    return parse(CHART_DOC)


def test_chart_data_reads_columns_and_series():
    document = _chart_document()
    block = document.datasets[0].blocks[0]
    data = charts.chart_data(block, document.datasets[0])
    assert data.categories == ["Q1", "Q2", "Q3"]
    assert [series.label for series in data.series] == ["emea", "amer"]
    assert data.series[0].values == [2.4, 2.9, 3.6]
    assert data.maximum == 3.6


def test_chart_data_refuses_missing_or_non_numeric_columns():
    document = parse("# T\n\n| a: str | b: str |\n|---|---|\n| x | y |\n\n```chart-bar\nx: a\ny: b\n```\n")
    block = document.datasets[0].blocks[0]
    with pytest.raises(MdtyConversionError, match="no numeric values"):
        charts.chart_data(block, document.datasets[0])


def test_chart_data_requires_both_properties():
    document = parse("# T\n\n| a: str |\n|---|\n| x |\n\n```chart-bar\nx: a\n```\n")
    block = document.datasets[0].blocks[0]
    with pytest.raises(MdtyConversionError, match="require x=<column> and y="):
        charts.chart_data(block, document.datasets[0])


def test_several_y_columns_are_validated_as_columns():
    document = parse(CHART_DOC.replace("y: emea, amer", "y: emea, nope"))
    messages = [issue.message for issue in validate(document)]
    assert any("no such column 'nope'" in message for message in messages)


# ---------------------------------------------------------------------------
# Charts — geometry
# ---------------------------------------------------------------------------


def test_value_scale_covers_the_data_with_nice_ticks():
    document = _chart_document()
    data = charts.chart_data(document.datasets[0].blocks[0], document.datasets[0])
    scale = charts.value_scale(data, zero_based=True)
    assert scale.low == 0.0 and scale.high >= data.maximum
    ticks = scale.ticks()
    assert len(ticks) >= 2
    assert ticks == sorted(ticks)
    assert scale.y(scale.low) > scale.y(scale.high)  # screen y grows downward


def test_band_scale_is_evenly_spaced_and_inside_the_frame():
    position = charts.band_x(4)
    starts = [position(index)[0] for index in range(4)]
    widths = {round(position(index)[1], 6) for index in range(4)}
    assert len(widths) == 1
    gaps = {round(b - a, 6) for a, b in itertools.pairwise(starts)}
    assert len(gaps) == 1
    assert starts[0] >= charts._LEFT_GUTTER
    assert starts[-1] + position(3)[1] <= charts.CHART_WIDTH


def test_series_colours_are_theme_tokens():
    assert charts.series_color(0) == "var(--mdty-accent)"
    assert charts.series_color(1) == "var(--mdty-info)"
    assert charts.series_color(len(charts.SERIES_TOKENS)) == charts.series_color(0)  # wraps


def test_format_number_is_readable():
    assert charts.format_number(2.0) == "2"
    assert charts.format_number(1234.0) == "1,234"
    assert charts.format_number(2.25) == "2.25"
    assert charts.format_number(12.34) == "12.34"
    assert charts.format_number(99.97) == "99.97"  # never rounded to 100.0
    assert charts.format_number(0.5) == "0.5"


# ---------------------------------------------------------------------------
# Charts — rendering
# ---------------------------------------------------------------------------


def test_bar_chart_renders_grouped_bars_with_tooltips():
    html = _html(CHART_DOC)
    assert 'class="chart"' in html
    assert 'class="mark"' in html
    assert html.count("<rect") == 6  # 3 quarters x 2 series
    assert "Q1 · emea: 2.4" in html  # native <title> tooltip
    assert "var(--mdty-accent)" in html and "var(--mdty-info)" in html
    assert "chart-legend" in html


def test_line_chart_renders_one_polyline_per_series():
    html = _html(CHART_DOC.replace("chart-bar", "chart-line"))
    assert html.count("<polyline") == 2
    assert html.count('class="mark" cx=') or html.count("circle") >= 6


def test_donut_chart_renders_arcs_with_share_legend():
    html = _html(CHART_DOC.replace("chart-bar", "chart-donut"))
    assert "stroke-dasharray" in html
    assert "circle" in html
    assert "33%" in html or "32%" in html  # shares are rounded, not exact guesses


def test_chart_marks_use_style_not_presentation_attributes():
    """``var()`` only resolves in CSS declarations — never in an attribute."""
    html = _html(CHART_DOC)
    assert 'fill="var(' not in html
    assert 'stroke="var(' not in html
    assert 'style="fill:var(--mdty-accent)"' in html


def test_chart_title_is_a_literal_not_a_column():
    document = parse(CHART_DOC)
    messages = [issue.message for issue in validate(document)]
    assert messages == []


def _axis_labels(categories: list[str]) -> list[tuple[str, str]]:
    """``(title, shown)`` for each x-axis label of a bar chart over *categories*."""
    import re

    rows = "".join(f"| {c} | {i + 1} |\n" for i, c in enumerate(categories))
    source = (
        "> format: mdty\n> version: 1.0\n> title: T\n> count: 1\n\n# D\n\n| name: str | n: int |\n|---|---|\n"
        + rows
        + "\n```chart-bar\nx: name\ny: n\n```\n"
    )
    html = default_registry().convert(parse(source), "html", options=ConvertOptions(htmx=False))
    return re.findall(r'<text class="axis"[^>]*><title>([^<]*)</title>([^<]*)</text>', html)


def test_a_crowded_axis_clips_labels_to_their_slot_and_an_open_one_does_not() -> None:
    long_names = [f"Committee number {i:02d} of many" for i in range(11)]
    crowded = _axis_labels(long_names)
    assert [t for t, _ in crowded] == long_names  # the hover text keeps everything
    slot = (charts.CHART_WIDTH - charts._LEFT_GUTTER - charts._RIGHT_GUTTER) / len(long_names)
    assert max(len(shown) for _, shown in crowded) <= slot / charts._LABEL_CHAR_PX
    assert len({shown for _, shown in crowded}) > 1 or all(shown.endswith("…") for _, shown in crowded)
    # An open axis keeps the plain rule: clipped at _LABEL_MAX only.
    open_axis = _axis_labels(long_names[:3])
    assert {len(shown) for _, shown in open_axis} == {charts._LABEL_MAX}
    assert _axis_labels(["ab", "cd"]) == [("ab", "ab"), ("cd", "cd")]
