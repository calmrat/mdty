"""Tests for the TMD type-spec parser."""

from __future__ import annotations

import pytest

from bdutils_mdtyparse.exceptions import MdtyTypeError
from bdutils_mdtyparse.language.types import ScalarType, parse_type_spec
from bdutils_mdtyparse.language.values import matches_regex


def test_scalar():
    spec = parse_type_spec("int")
    assert spec.scalar is ScalarType.INT
    assert not spec.optional


def test_optional():
    spec = parse_type_spec("str?")
    assert spec.optional


def test_array():
    spec = parse_type_spec("str[]")
    assert spec.array


def test_enum():
    spec = parse_type_spec("enum(pending|done|failed)")
    assert spec.enum == ("pending", "done", "failed")


def test_default():
    spec = parse_type_spec("int = 0")
    assert spec.default == "0"


def test_range():
    spec = parse_type_spec("int [0..150]")
    assert spec.range == (0.0, 150.0)


def test_regex():
    spec = parse_type_spec("str [^[a-z]+$]")
    assert spec.regex == "^[a-z]+$"


def test_description():
    spec = parse_type_spec('int "age in years"')
    assert spec.description == "age in years"


def test_fk():
    spec = parse_type_spec("int -> Organizations.id")
    assert spec.fk == ("Organizations", "id")


def test_composed_left_to_right():
    spec = parse_type_spec('int? [0..150] "age"')
    assert spec.optional
    assert spec.range == (0.0, 150.0)
    assert spec.description == "age"


def test_inline_object():
    spec = parse_type_spec("{city: str, zip: str}")
    assert spec.inline is not None
    assert spec.inline["city"].scalar is ScalarType.STR
    assert spec.inline["zip"].scalar is ScalarType.STR


def test_unknown_type():
    with pytest.raises(MdtyTypeError):
        parse_type_spec("bogus")


def test_empty():
    with pytest.raises(MdtyTypeError):
        parse_type_spec("")


def test_annotation_modifier():
    spec = parse_type_spec("bool @ui.check")
    assert spec.scalar is ScalarType.BOOL
    assert [a.concept for a in spec.annotations] == ["ui.check"]


def test_annotation_composes_after_other_modifiers():
    spec = parse_type_spec('str? "label" @ui.legend')
    assert spec.optional
    assert spec.description == "label"
    assert spec.annotations[0].concept == "ui.legend"


def test_multiple_annotations_in_order():
    spec = parse_type_spec("enum(x86|arm) @css.color(value=x86, color=#d9480f) @ui.legend")
    assert [a.concept for a in spec.annotations] == ["css.color", "ui.legend"]
    assert spec.annotations[0].arg("color") == "#d9480f"


def test_email_default_is_not_an_annotation():
    spec = parse_type_spec("str = a@b.com")
    assert spec.default == "a@b.com"
    assert spec.annotations == ()


def test_malformed_annotation_raises():
    with pytest.raises(MdtyTypeError):
        parse_type_spec("bool @ui")


def test_inline_object_can_annotate():
    spec = parse_type_spec("{city: str, zip: str} @ui.check")
    assert spec.inline is not None
    assert spec.annotations[0].concept == "ui.check"


def test_regex_constraint_is_the_whole_pattern_in_brackets():
    """``[regex]`` brackets are delimiters around a *complete* pattern.

    A pattern that itself needs a character class nests: ``[[a-z0-9-]+]``
    is the regex ``[a-z0-9-]+``.  Expressed any other way the brackets would
    mean two different things, so this pins the one meaning.
    """
    spec = parse_type_spec("str [[a-z0-9-]+]")
    assert spec.regex == "[a-z0-9-]+"
    assert spec.range is None
    assert matches_regex("edge-01", spec.regex)
    assert not matches_regex("Edge 01", spec.regex)


def test_range_is_not_a_regex():
    spec = parse_type_spec("int [0..10]")
    assert spec.range == (0.0, 10.0)
    assert spec.regex is None


def test_template_bodies_do_not_escape_enum_pipes():
    """A template line is one definition, not a table row: no escaping."""
    from bdutils_mdtyparse import parse

    document = parse("```template(t)\nkind: enum(a|b|c) = a\n```\n")
    template = document.templates["t"]
    assert template.columns[0].type_spec.enum == ("a", "b", "c")


def test_dataset_header_cells_still_escape_enum_pipes():
    """In a table row the pipe is the cell delimiter, so it must escape."""
    from bdutils_mdtyparse import parse

    document = parse("# T\n\n| kind: enum(a\\|b) |\n|---|\n| a |\n")
    assert document.datasets[0].columns[0].type_spec.enum == ("a", "b")


def test_duplicate_modifiers_are_rejected():
    for expression in (
        "int??",
        "str[][]",
        "int [0..5] [0..9]",
        'str "a" "b"',
        "int -> T.c -> T.d",
        "str enum(a) enum(b)",
    ):
        with pytest.raises(MdtyTypeError, match="duplicate"):
            parse_type_spec(expression)


def test_duplicate_inline_fields_are_rejected():
    with pytest.raises(MdtyTypeError, match="duplicate inline field"):
        parse_type_spec("{a: str, a: int}")


def test_duplicate_inline_values_are_rejected():
    from bdutils_mdtyparse import parse

    with pytest.raises(MdtyTypeError, match="given twice"):
        parse("# T\n\n| p: {a: int} |\n|---|\n| {a: 1, a: 2} |\n")
