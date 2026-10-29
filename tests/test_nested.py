"""Nested data — inline objects, dot-path columns, objects in arrays (§3.3).

Parsing those shapes is covered in ``test_values``; this file is the
*rendering* contract: no target may dump raw JSON at a reader, and a
spreadsheet target must flatten a structure into columns instead of hiding it
in one cell.
"""

from __future__ import annotations

import json

from bdutils_mdtyparse import parse
from bdutils_mdtyparse.plugins import default_registry

DOC = """\
> format: mdty
> version: 1.0

# Sites

| name: str | address.city: str | address.zip: str | geo: {lat: float, lon: float}[] | host: {region: {code: str, zone: int}, rack: str} |
|-----------|------------------|-----------------|------------------------------------------|---------------------------------------------------|
| edge-01 | Berlin | 10115 | {lat: 52.52, lon: 13.4}, {lat: 52.39, lon: 13.06} | {region: {code: eu-central, zone: 1}, rack: r4} |
"""


def _document():
    return parse(DOC)


def test_html_renders_pairs_never_json():
    html = default_registry().convert(_document(), "html")
    assert '<span class="nested"><span class="pair"><i class="key">region:</i>' in html
    assert "&quot;region&quot;" not in html and '{"region"' not in html
    # Nested twice: the object inside `host` renders as its own pair group.
    assert '<i class="key">code:</i>eu-central' in html
    # Two objects in the array + the host object + its region = four groups.
    assert html.count('class="nested"') == 4


def test_markdown_renders_pairs_and_braces_array_elements():
    text = default_registry().convert(_document(), "md")
    assert "region: code: eu-central, zone: 1, rack: r4" in text
    assert "({lat: 52.52, lon: 13.4}, {lat: 52.39, lon: 13.06})" in text


def test_csv_flattens_objects_into_dotted_columns():
    text = default_registry().convert(_document(), "csv")
    header, row = text.splitlines()[:2]
    assert header == "name,address.city,address.zip,geo,host.region.code,host.region.zone,host.rack"
    assert row == (
        "edge-01,Berlin,10115,"
        '"[{""lat"": 52.52, ""lon"": 13.4}, {""lat"": 52.39, ""lon"": 13.06}]",'
        "eu-central,1,r4"
    )


def test_json_keeps_the_structure():
    document = json.loads(default_registry().convert(_document(), "json"))[0]
    row = document["rows"][0]
    assert row[3] == [{"lat": 52.52, "lon": 13.4}, {"lat": 52.39, "lon": 13.06}]
    assert row[4] == {"region": {"code": "eu-central", "zone": 1}, "rack": "r4"}


def test_a_cards_block_can_bind_a_nested_column():
    doc = parse(DOC + "\n```cards\ntitle: name\nbody: host\n```\n")
    html = default_registry().convert(doc, "html")
    assert 'class="card-body"' in html
    assert '<i class="key">rack:</i>' in html
