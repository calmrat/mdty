"""Tests for the canonical writer — ``Document → mdty`` round-trips (§9)."""

from __future__ import annotations

import datetime as dt
import uuid
from pathlib import Path

import pytest

from bdutils_mdtyparse import parse
from bdutils_mdtyparse.language.embeds import Embed
from bdutils_mdtyparse.language.models import Column, Dataset, Document, Metadata, to_jsonable
from bdutils_mdtyparse.language.sentinels import MISSING, NA, UNKNOWN
from bdutils_mdtyparse.language.types import ScalarType, TypeSpec
from bdutils_mdtyparse.language.writer import write_document
from bdutils_mdtyparse.plugins import default_registry

FIXTURES = Path(__file__).parent / "fixtures"
EXAMPLE = Path(__file__).parent.parent / "examples" / "structured" / "web" / "simd-crypto-timeline.mdty"

FIXTURE_FILES = sorted(FIXTURES.glob("*.mdty"))


def _round_trip(text: str) -> Document:
    """Parse, write, parse — assert the two documents are identical."""
    first = parse(text)
    written = write_document(first)
    second = parse(written)
    assert to_jsonable(second) == to_jsonable(first)
    assert write_document(second) == written  # canonical form is a fixed point
    return second


# ---------------------------------------------------------------------------
# Round-trips
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", [pytest.param(path, id=path.name) for path in FIXTURE_FILES])
def test_fixtures_round_trip(path: Path):
    _round_trip(path.read_text(encoding="utf-8"))


def test_the_shipped_example_round_trips():
    document = _round_trip(EXAMPLE.read_text(encoding="utf-8"))
    assert [ds.name for ds in document.datasets] == ["Milestones", "Sources"]


def test_inherited_columns_are_written_as_bare_names():
    text = (
        '```template(metric)\nvalue: float [0..1] "Reading"\n```\n'
        "# T\n\n> format: mdty\n> version: 1.0\n> template: metric\n\n| value |\n|------|\n| 0.5 |\n"
    )
    written = write_document(parse(text))
    assert "| value |" in written  # not "value: float …"
    document = _round_trip(text)
    column = document.datasets[0].column("value")
    assert column is not None
    assert column.inherited and column.origin == "metric"


def test_comments_are_not_written_back():
    written = write_document(parse("<!-- note -->\n\n# T\n\n| a: int |\n|---|\n| 1 |\n"))
    assert "<!--" not in written


def test_blank_document_is_just_a_newline():
    assert write_document(Document()) == "\n"


# ---------------------------------------------------------------------------
# Canonical forms
# ---------------------------------------------------------------------------


def test_metadata_precedes_the_heading_and_keeps_its_order():
    document = parse(
        "> source: somewhere\n> format: mdty\n> version: 1.0\n\n# T\n\n| a: int |\n|---|\n| 1 |\n"
    )
    written = write_document(document)
    assert written.startswith("> format: mdty\n> version: 1.0\n> source: somewhere\n\n# T\n")


def test_metadata_extras_are_sorted_for_stability():
    document = parse("> zeta: 1\n> alpha: 2\n\n# T\n\n| a: int |\n|---|\n| 1 |\n")
    assert "> alpha: 2\n> zeta: 1" in write_document(document)


def test_metadata_count_is_kept_and_annotations_come_last():
    metadata = Metadata(format="mdty", version="1.0", count=3)
    dataset = Dataset(
        name="T",
        columns=[Column(name="a", type_spec=TypeSpec(scalar=ScalarType.INT))],
        rows=[[1]],
        metadata=metadata,
    )
    written = write_document(Document(datasets=[dataset]))
    assert "> count: 3" in written


def test_blocks_and_embeds_are_written_after_the_rows():
    document = parse(
        "# T\n\n| a: int |\n|---|\n| 1 |\n\n```timeline\nx: a\n```\n\n```embed(mermaid)\ngraph TD\n```\n"
    )
    written = write_document(document)
    assert "```timeline\nx: a\n```" in written
    assert "```embed(mermaid)\ngraph TD\n```" in written
    assert written.index("| 1 |") < written.index("```timeline")


def test_templates_are_written_before_datasets():
    written = write_document(
        parse("```template(t)\na: int\n```\n\n# T\n\n> template: t\n\n| a |\n|---|\n| 1 |\n")
    )
    assert written.startswith("```template(t, merge=override)\na: int\n```")
    assert written.index("```template(") < written.index("# T")


def test_the_registry_target_uses_the_same_writer():
    document = parse("# T\n\n| a: int |\n|---|\n| 1 |\n")
    assert default_registry().convert(document, "mdty") == write_document(document)


# ---------------------------------------------------------------------------
# Cell values — the sharp edges
# ---------------------------------------------------------------------------

TRICKY_STRINGS = [
    "",
    " x ",
    "|",
    "\\",
    "`",
    "a\nb",
    "line\n",
    "\n",
    "null",
    "UNKNOWN",
    "N/A",
    "nan",
    "true",
    '"quoted"',
    '"',
    "x|y\\z`q",
]


def _cell_document(value: object, spec: TypeSpec | None = None) -> Document:
    return Document(
        datasets=[
            Dataset(
                name="T",
                columns=[Column(name="v", type_spec=spec or TypeSpec())],
                rows=[[value]],
            )
        ]
    )


def test_tricky_strings_round_trip():
    for value in TRICKY_STRINGS:
        written = write_document(_cell_document(value))
        parsed = parse(written)
        assert parsed.datasets[0].rows == [[value]], repr(value)
        assert write_document(parsed) == written, repr(value)


def test_sentinels_round_trip():
    document = _cell_document(MISSING)
    document.datasets[0].rows = [[MISSING], [UNKNOWN], [NA]]
    assert parse(write_document(document)).datasets[0].rows == [[MISSING], [UNKNOWN], [NA]]


def test_null_round_trips_for_optional_columns():
    spec = TypeSpec(scalar=ScalarType.INT, optional=True)
    document = _cell_document(None, spec)
    assert parse(write_document(document)).datasets[0].rows == [[None]]


def test_scalars_round_trip():
    spec = TypeSpec(scalar=ScalarType.STR)
    values = [
        True,
        False,
        42,
        3.5,
        dt.date(2011, 3, 4),
        dt.datetime(2011, 3, 4, 5, 6, 7),
        uuid.UUID("2b3b9e3e-3c3a-4a0e-9a2f-9fdb2f5e5f11"),
    ]
    document = Document(
        datasets=[
            Dataset(
                name="T",
                columns=[Column(name=f"c{index}", type_spec=spec) for index in range(len(values))],
                rows=[values],
            )
        ]
    )
    written = write_document(document)
    parsed = parse(written)
    assert write_document(parsed) == written


def test_enum_columns_round_trip():
    spec = TypeSpec(enum=("x86", "arm"), scalar=ScalarType.STR)
    document = _cell_document("x86", spec)
    written = write_document(document)
    assert r"enum(x86\|arm)" in written
    assert parse(written).datasets[0].columns[0].type_spec.enum == ("x86", "arm")


def test_string_arrays_round_trip():
    spec = TypeSpec(scalar=ScalarType.STR, array=True)
    document = _cell_document(["a", "b,c", "d | e"], spec)
    assert parse(write_document(document)).datasets[0].rows == [[["a", "b,c", "d | e"]]]


def test_inline_objects_round_trip():
    spec = TypeSpec(inline={"color": TypeSpec(scalar=ScalarType.STR)})
    document = _cell_document({"color": "#d9480f"}, spec)
    assert parse(write_document(document)).datasets[0].rows == [[{"color": "#d9480f"}]]


def test_embeds_round_trip():
    spec = TypeSpec(embed=Embed(syntax="mermaid", content=""))
    document = _cell_document(Embed(syntax="mermaid", content="graph TD"), spec)
    parsed = parse(write_document(document))
    value = parsed.datasets[0].rows[0][0]
    assert isinstance(value, Embed)
    assert value.to_text() == "graph TD"


# ── JSON cells and array elements (§3.4, §4.6, §9.2) ────────────────────────


def test_json_object_cells_round_trip():
    _round_trip('# T\n\n| payload: json |\n|---|\n| {"a": 1, "b": [2, 3]} |\n')


def test_json_string_and_scalar_cells_round_trip():
    _round_trip('# T\n\n| payload: json |\n|---|\n| "text" |\n| 42 |\n| true |\n')


def test_json_array_elements_round_trip():
    _round_trip('# T\n\n| points: json[] |\n|---|\n| [1, 2], {"lat": 3}, [5, 6] |\n')


def test_a_string_array_element_with_brackets_round_trips():
    _round_trip('# T\n\n| tags: str[] |\n|---|\n| "[a, b]", c |\n')
