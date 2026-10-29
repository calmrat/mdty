"""Tests for cell value parsing — sentinels, scalars, arrays, nested objects."""

from __future__ import annotations

import datetime as _dt
import math
import uuid

import pytest

from bdutils_mdtyparse.exceptions import MdtyTypeError
from bdutils_mdtyparse.language.sentinels import MISSING, NA, UNKNOWN
from bdutils_mdtyparse.language.types import parse_type_spec
from bdutils_mdtyparse.language.values import matches_regex, parse_cell


def test_null():
    assert parse_cell("null", parse_type_spec("str?")) is None


def test_empty_is_missing():
    assert parse_cell("", parse_type_spec("str?")) is MISSING


def test_unknown():
    assert parse_cell("UNKNOWN", parse_type_spec("str?")) is UNKNOWN


def test_na():
    assert parse_cell("N/A", parse_type_spec("str?")) is NA


def test_default_applies_to_missing_only():
    spec = parse_type_spec("int = 0")
    assert parse_cell("", spec) == 0
    assert parse_cell("null", spec) is None


def test_int():
    assert parse_cell("42", parse_type_spec("int")) == 42


def test_float():
    assert parse_cell("3.14", parse_type_spec("float")) == 3.14


def test_bool():
    assert parse_cell("true", parse_type_spec("bool")) is True
    assert parse_cell("false", parse_type_spec("bool")) is False


def test_date():
    assert parse_cell("2026-09-06", parse_type_spec("date")) == _dt.date(2026, 9, 6)


def test_datetime():
    assert parse_cell("2026-09-06T14:30:00Z", parse_type_spec("datetime")) == _dt.datetime(
        2026, 9, 6, 14, 30, tzinfo=_dt.UTC
    )


def test_time():
    assert parse_cell("14:30:00", parse_type_spec("time")) == _dt.time(14, 30)


def test_uuid():
    u = uuid.uuid4()
    assert parse_cell(str(u), parse_type_spec("uuid")) == u


def test_url():
    assert parse_cell("https://example.com/x", parse_type_spec("url")) == "https://example.com/x"


def test_url_rejects_relative():
    with pytest.raises(MdtyTypeError):
        parse_cell("example.com/x", parse_type_spec("url"))


def test_email():
    assert parse_cell("a@b.com", parse_type_spec("email")) == "a@b.com"


def test_json():
    assert parse_cell('{"a": 1}', parse_type_spec("json")) == {"a": 1}


def test_nan_float():
    assert math.isnan(parse_cell("nan", parse_type_spec("float")))


def test_array():
    assert parse_cell("vip,team", parse_type_spec("str[]")) == ["vip", "team"]


def test_empty_array():
    assert parse_cell("[]", parse_type_spec("str[]")) == []


def test_array_quoted_comma():
    assert parse_cell('"a, b", c', parse_type_spec("str[]")) == ["a, b", "c"]


def test_inline_object():
    spec = parse_type_spec("{city: str, zip: str}")
    assert parse_cell("{city: NYC, zip: 10001}", spec) == {"city": "NYC", "zip": "10001"}


def test_inline_object_may_nest():
    spec = parse_type_spec("{region: {code: str, zone: int}, rack: str}")
    value = parse_cell("{region: {code: eu-central, zone: 1}, rack: r4}", spec)
    assert value == {"region": {"code": "eu-central", "zone": 1}, "rack": "r4"}


def test_an_array_of_objects_splits_on_the_outer_commas_only():
    spec = parse_type_spec("{lat: float, lon: float}[]")
    value = parse_cell("{lat: 52.52, lon: 13.4}, {lat: 52.39, lon: 13.06}", spec)
    assert value == [{"lat": 52.52, "lon": 13.4}, {"lat": 52.39, "lon": 13.06}]


def test_a_quoted_object_element_is_unwrapped():
    """The writer quotes an element that contains commas; it must re-parse."""
    spec = parse_type_spec("{lat: float, lon: float}[]")
    assert parse_cell('"{lat: 1.5, lon: 2.5}", {lat: 3, lon: 4}', spec) == [
        {"lat": 1.5, "lon": 2.5},
        {"lat": 3.0, "lon": 4.0},
    ]


def test_a_json_array_keeps_its_commas_inside_braces():
    spec = parse_type_spec("json[]")
    assert parse_cell('{"a": 1, "b": 2}, {"c": 3}', spec) == [{"a": 1, "b": 2}, {"c": 3}]


def test_invalid_int():
    with pytest.raises(MdtyTypeError):
        parse_cell("abc", parse_type_spec("int"))


def test_matches_regex_uncompilable_pattern_is_non_match_not_raise():
    """An uncompilable [regex] constraint must not propagate re.error —
    validate() documents that it never raises on data issues."""
    assert matches_regex("anything", "(unterminated") is False
