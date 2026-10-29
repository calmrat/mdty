"""Tests for the annotation primitive — ``@domain.name(k=v, …)``."""

from __future__ import annotations

import pytest

from bdutils_mdtyparse.exceptions import MdtyTypeError
from bdutils_mdtyparse.language.annotations import (
    Annotation,
    annotations_named,
    first_annotation,
    parse_annotation,
)


def test_flag_annotation():
    annotation, consumed = parse_annotation("@ui.check")
    assert annotation.concept == "ui.check"
    assert annotation.args == {}
    assert consumed == len("@ui.check")
    assert not annotation.has("glyph")


def test_annotation_with_args():
    text = "@css.color(value=x86, color=#d9480f) trailing"
    annotation, consumed = parse_annotation(text)
    assert annotation.args == {"value": "x86", "color": "#d9480f"}
    assert consumed == len("@css.color(value=x86, color=#d9480f)")


def test_quoted_value_may_contain_commas_and_spaces():
    annotation, _ = parse_annotation('@ui.badge(label="a, b")')
    assert annotation.arg("label") == "a, b"


def test_quoted_value_unescapes_quotes():
    annotation, _ = parse_annotation('@ui.label(value=arm, label="Ar\\"m")')
    assert annotation.arg("label") == 'Ar"m'


def test_bare_flag_argument():
    annotation, _ = parse_annotation("@ui.check(glyph=\u2713, muted)")
    assert annotation.arg("glyph") == "\u2713"
    assert annotation.has("muted")
    assert annotation.arg("muted") == ""


def test_arg_default():
    annotation, _ = parse_annotation("@ui.check")
    assert annotation.arg("tone", "accent") == "accent"


def test_duplicate_argument_rejected():
    with pytest.raises(MdtyTypeError, match="duplicate argument"):
        parse_annotation("@css.color(value=x86, value=arm)")


@pytest.mark.parametrize("text", ["@ui", "@", "@ui.", "@UI.check", "@ui..check", "@ ui.check"])
def test_malformed_annotation_rejected(text):
    with pytest.raises(MdtyTypeError):
        parse_annotation(text)


def test_empty_value_rejected():
    with pytest.raises(MdtyTypeError, match="empty value"):
        parse_annotation("@ui.check(glyph=)")


def test_bare_value_with_space_needs_quoting():
    with pytest.raises(MdtyTypeError, match="needs quoting"):
        parse_annotation("@ui.badge(label=two words)")


def test_unterminated_arguments_rejected():
    with pytest.raises(MdtyTypeError, match="unterminated"):
        parse_annotation("@ui.check(glyph=\u2713")


def test_empty_argument_rejected():
    with pytest.raises(MdtyTypeError, match="empty argument"):
        parse_annotation("@ui.check(,)")


def test_str_roundtrip():
    assert str(Annotation("ui.check")) == "@ui.check"
    assert str(Annotation("css.color", {"value": "x86"})) == "@css.color(value='x86')"


def test_to_jsonable():
    assert Annotation("ui.check", {"glyph": "\u2713"}).to_jsonable() == {
        "concept": "ui.check",
        "args": {"glyph": "\u2713"},
    }


def test_helpers_filter_by_concept():
    annotations = [Annotation("ui.check"), Annotation("css.color", {"value": "x86"}), Annotation("ui.check")]
    assert len(annotations_named(annotations, "ui.check")) == 2
    assert first_annotation(annotations, "css.color") == Annotation("css.color", {"value": "x86"})
    assert first_annotation(annotations, "nope") is None
