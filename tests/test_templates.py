"""Tests for templates — extends, merge strategies and relationships (§10.6)."""

from __future__ import annotations

from pathlib import Path

import pytest

from bdutils_mdtyparse import parse, parse_file, validate
from bdutils_mdtyparse.exceptions import MdtyParseError
from bdutils_mdtyparse.language.models import to_jsonable
from bdutils_mdtyparse.plugins import default_registry

FIXTURES = Path(__file__).parent / "fixtures"

BASE = """```template(metric)
value: float [0..1] "Reading"
unit: enum(c|f) = c
@ui.table(group=value)
```

"""


def _document(
    header: str, *, meta: str = "> format: mdty\n> version: 1.0\n> template: metric", base: str = BASE
) -> str:
    return base + f"# T\n\n{meta}\n\n{header}\n|------|\n"


def test_template_declaration_is_parsed():
    doc = parse(BASE)
    template = doc.templates["metric"]
    assert template.merge == "override"
    assert template.extends is None
    assert [c.name for c in template.columns] == ["value", "unit"]
    assert template.columns[0].origin == "metric"
    assert template.annotations[0].concept == "ui.table"


def test_bare_column_name_inherits_the_definition():
    doc = parse(_document("| value |"))
    column = doc.datasets[0].column("value")
    assert column is not None
    assert column.origin == "metric"
    assert column.type_spec.range == (0.0, 1.0)
    assert column.type_spec.description == "Reading"


def test_dataset_annotations_merge_with_the_template():
    doc = parse(
        _document("| value |", meta="> format: mdty\n> version: 1.0\n> template: metric\n> @ui.badge")
    )
    assert [a.concept for a in doc.datasets[0].annotations] == ["ui.badge", "ui.table"]
    assert validate(doc) == []


def test_typed_redeclaration_overrides_and_keeps_template_annotations():
    doc = parse(_document("| value: int |"))
    column = doc.datasets[0].column("value")
    assert column is not None
    assert column.type_spec.scalar.value == "int"
    assert column.type_spec.range is None  # override: the declaration stands alone
    assert column.origin is None


def test_merge_strategy_fills_the_gaps():
    text = BASE.replace("(metric)", "(metric, merge=merge)").replace(
        'value: float [0..1] "Reading"', 'value: float [0..100] "Percent"'
    )
    doc = parse(_document("| value: int |", base=text))
    spec = doc.datasets[0].column("value").type_spec
    assert spec.scalar.value == "int"  # declared wins
    assert spec.range == (0.0, 100.0)  # declared wins
    assert spec.description == "Percent"
    assert doc.datasets[0].column("value").origin == "metric"


def test_keep_strategy_reports_the_dropped_declaration():
    doc = parse(_document("| value: int |", base=BASE.replace("(metric)", "(metric, merge=keep)")))
    column = doc.datasets[0].column("value")
    assert column.type_spec.scalar.value == "float"
    notes = [i for i in validate(doc) if "merge=keep" in i.message]
    assert [n.severity for n in notes] == ["warning"]


def test_error_strategy_reports_the_redeclaration():
    doc = parse(_document("| value: int |", base=BASE.replace("(metric)", "(metric, merge=error)")))
    errors = [i for i in validate(doc) if "merge=error" in i.message]
    assert [i.severity for i in errors] == ["error"]


def test_template_extends_inherits_shape_and_adds_columns():
    text = BASE + "```template(percent, extends=metric, merge=merge)\nbase: int\npercent: float\n```\n"
    doc = parse(text)
    assert [c.name for c in doc.templates["percent"].columns] == ["value", "unit", "base", "percent"]
    assert [a.concept for a in doc.templates["percent"].annotations] == ["ui.table"]


def test_relational_columns_are_inherited():
    doc = parse(
        BASE
        + "```template(linked, extends=metric)\nowner: str -> People.id\n```\n"
        + "# T\n\n> format: mdty\n> version: 1.0\n> template: linked\n\n| value | owner |\n|------|------|\n| 0.5 | p1 |\n"
        + "\n# People\n\n| id: str |\n|---|\n| p1 |\n"
    )
    column = doc.datasets[0].column("owner")
    assert column.type_spec.fk == ("People", "id")
    assert validate(doc) == []


def test_broken_inherited_relationship_is_an_error():
    doc = parse(
        BASE
        + "```template(linked, extends=metric)\nowner: str -> People.id\n```\n"
        + "# T\n\n> template: linked\n\n| value | owner |\n|------|------|\n| 0.5 | p1 |\n"
        + "\n# People\n\n| name: str |\n|---|\n| p1 |\n"
    )
    assert any(i.severity == "error" and "People" in i.message for i in validate(doc))


@pytest.mark.parametrize(
    ("text", "match"),
    [
        (BASE + "```template(metric)\nvalue: int\n```\n", "duplicate template"),
        (BASE + "# T\n\n> template: nope\n\n| a: int |\n|---|\n| 1 |\n", "unknown template 'nope'"),
        (BASE + "```template(kid, extends=nope)\nvalue: int\n```\n", "unknown parent template"),
        (BASE + "```template(kid, extends=metric, merge=bogus)\n```\n", "unknown merge strategy"),
        (BASE + "```template(kid, extends=metric)\nother\n```\n", "not defined by"),
        ("> version: 1.0\n# T\n\n| bare |\n|---|\n| x |\n", "missing ':'"),
        (BASE + "# T\n\n> template: metric\n\n| other |\n|---|\n| x |\n", "not defined by"),
        (BASE + "```template(x", "unclosed content"),
    ],
)
def test_template_errors(text, match):
    with pytest.raises(MdtyParseError, match=match):
        parse(text)


def test_templates_must_precede_their_use():
    with pytest.raises(MdtyParseError, match="unknown template"):
        parse("# T\n\n> template: late\n\n| a: int |\n|---|\n| 1 |\n\n```template(late)\na: int\n```\n")


def test_template_declared_after_a_dataset_is_fine_for_later_datasets():
    doc = parse(
        "# First\n\n| a: int |\n|---|\n| 1 |\n\n"
        "```template(metric)\nvalue: float\n```\n"
        "# Second\n\n> template: metric\n\n| value |\n|-------|\n| 0.5 |\n"
    )
    assert doc.datasets[0].column("a").origin is None
    assert doc.datasets[1].column("value").origin == "metric"


def test_template_body_comments_are_ignored():
    doc = parse(
        "```template(metric)\n%% a comment\n# another comment\nvalue: float\n<!-- a note --> unit: str\n```\n"
    )
    assert [c.name for c in doc.templates["metric"].columns] == ["value", "unit"]


def test_json_export_records_template_and_origin():
    exported = to_jsonable(parse(_document("| value |")))[0]
    assert exported["template"] == "metric"
    assert exported["columns"][0]["origin"] == "metric"


def test_converters_see_the_resolved_columns():
    html = default_registry().convert(parse(_document("| value |")), "html")
    assert "<th>Reading</th>" in html  # the template's description is the label


def test_fixture_document_is_clean():
    doc = parse_file(FIXTURES / "templates.mdty")
    assert validate(doc) == []
    assert doc.templates["reading"].extends == "event"
    readings = doc.datasets[0]
    assert [c.name for c in readings.columns] == ["id", "ts", "kind", "value", "note"]
    assert readings.column("id").origin == "event"  # declared by the parent template
    assert readings.column("value").origin == "reading"  # declared by the child template
    assert readings.column("value").type_spec.range == (0.0, 1.0)
    assert readings.column("value").type_spec.description == "Reading"
    note = readings.column("note")  # declared here, filled in by `merge`
    assert note.origin == "reading"
    assert note.type_spec.description == "Note"
    assert [a.concept for a in readings.annotations] == ["ui.badge", "ui.table"]
