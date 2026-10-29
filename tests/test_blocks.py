"""Tests for fenced blocks — the component primitive (§10)."""

from __future__ import annotations

import pytest

from bdutils_mdtyparse.exceptions import MdtyParseError
from bdutils_mdtyparse.language.parser import parse
from bdutils_mdtyparse.plugins import default_registry

DOCUMENT = """# Milestones

> format: mdty
> version: 1.0

| year: int | simd: bool @ui.check |
|-----------|----------------------|
| 2013      | true                 |

```timeline
x: year
marker: arch
```
"""


def test_block_parses_into_the_dataset():
    ds = parse(DOCUMENT).datasets[0]
    assert len(ds.blocks) == 1
    block = ds.blocks[0]
    assert block.type == "timeline"
    assert block.properties == {"x": "year", "marker": "arch"}
    assert block.body == "x: year\nmarker: arch"
    assert block.line == 10


def test_block_body_keeps_blank_lines_and_comments_out_of_properties():
    text = DOCUMENT.replace("marker: arch", "marker: arch\n\nlanes: simd")
    block = parse(text).datasets[0].blocks[0]
    assert block.properties == {"x": "year", "marker": "arch", "lanes": "simd"}


def test_block_value_may_contain_colons_and_commas():
    text = DOCUMENT.replace("x: year", "lanes: simd, sha256, aes")
    block = parse(text).datasets[0].blocks[0]
    assert block.properties["lanes"] == "simd, sha256, aes"


def test_multiple_blocks_keep_document_order():
    text = DOCUMENT + "\n```timeline\nx: year\n```\n"
    blocks = parse(text).datasets[0].blocks
    assert [b.type for b in blocks] == ["timeline", "timeline"]
    assert blocks[0].line < blocks[1].line


def test_block_before_any_dataset_is_an_error():
    with pytest.raises(MdtyParseError, match="fenced content before any dataset header"):
        parse("```timeline\nx: year\n```\n")


def test_unclosed_block_is_an_error():
    with pytest.raises(MdtyParseError, match="unclosed content"):
        parse("# T\n\n```timeline\nx: year\n")


def test_block_without_a_type_is_an_error_under_the_1_0_rule():
    with pytest.raises(MdtyParseError, match="without a type"):
        parse("> version: 1.0\n\n# T\n\n```\nx: year\n```\n")


def test_bad_property_line_is_an_error():
    with pytest.raises(MdtyParseError, match="expected 'key: value'"):
        parse("# T\n\n```timeline\njust a sentence\n```\n")


def test_duplicate_property_is_an_error():
    with pytest.raises(MdtyParseError, match="duplicate property"):
        parse("# T\n\n```timeline\nx: year\nx: arch\n```\n")


def test_block_is_exported_in_json():
    from bdutils_mdtyparse.language.models import to_jsonable

    exported = to_jsonable(parse(DOCUMENT))[0]
    assert exported["blocks"] == [{"type": "timeline", "properties": {"x": "year", "marker": "arch"}}]


def test_timeline_without_check_columns_falls_back_to_marker_lanes():
    """No checks, but a marker: the marker's values become the lanes."""
    document = parse(
        "# T\n\n| year: int | arch: str |\n|------|------|\n| 2011 | x86 |\n| 2012 | arm |\n"
        "\n```timeline\nx: year\nmarker: arch\n```\n"
    )
    html = default_registry().convert(document, "html")
    assert 'class="lane-label"' in html
    assert ">x86<" in html and ">arm<" in html
    assert html.count('class="marker"') == 2


def test_timeline_with_nothing_to_plot_explains_itself():
    """A document converts even when a component has nothing to draw (§10.3)."""
    document = parse(
        "# T\n\n| year: int | note: str |\n|------|------|\n| 2011 | a |\n\n```timeline\nx: year\n```\n"
    )
    html = default_registry().convert(document, "html")
    assert "timeline needs at least one check" in html
