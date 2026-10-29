"""Tests for TMD validation — constraints, sentinels, count, FK integrity."""

from __future__ import annotations

from pathlib import Path

from bdutils_mdtyparse.language.parser import parse_file
from bdutils_mdtyparse.validate import validate

FIXTURES = Path(__file__).parent / "fixtures"


def test_contacts_valid():
    doc = parse_file(FIXTURES / "contacts.mdty")
    assert validate(doc) == []


def test_relationships_fk_error():
    doc = parse_file(FIXTURES / "relationships.mdty")
    issues = validate(doc)
    fk_issues = [i for i in issues if "not found in Organizations.id" in i.message]
    assert len(fk_issues) == 1
    assert fk_issues[0].severity == "error"


def test_nested_range_error():
    doc = parse_file(FIXTURES / "nested.mdty")
    issues = validate(doc)
    range_issues = [i for i in issues if "out of range" in i.message]
    assert len(range_issues) == 1


def test_enum_violation():
    from bdutils_mdtyparse.language.parser import parse

    text = """# T

| status: enum(pending\\|done) |
|----------------------------|
| failed                     |
"""
    doc = parse(text)
    issues = validate(doc)
    assert any("not in enum" in i.message for i in issues)


def test_required_null_error():
    from bdutils_mdtyparse.language.parser import parse

    text = """# T

| a: int |
|--------|
| null   |
"""
    doc = parse(text)
    issues = validate(doc)
    assert any("null in required column" in i.message for i in issues)


def test_required_missing_error():
    from bdutils_mdtyparse.language.parser import parse

    text = """# T

| a: int |
|--------|
|        |
"""
    doc = parse(text)
    issues = validate(doc)
    assert any("empty cell in required column" in i.message for i in issues)


def test_count_mismatch_warning():
    from bdutils_mdtyparse.language.parser import parse

    text = """# T

> count: 5

| a: int |
|--------|
| 1      |
"""
    doc = parse(text)
    issues = validate(doc)
    assert any("count 5 != actual row count 1" in i.message for i in issues)


def test_unknown_format_error():
    from bdutils_mdtyparse.language.parser import parse

    text = """# T

> format: bogus

| a: int |
|--------|
| 1      |
"""
    doc = parse(text)
    issues = validate(doc)
    assert any("unknown format" in i.message for i in issues)


def test_regex_violation():
    from bdutils_mdtyparse.language.parser import parse

    text = """# T

| code: str [^[A-Z]{3}$] |
|-------------------------|
| abc                     |
"""
    doc = parse(text)
    issues = validate(doc)
    assert any("does not match" in i.message for i in issues)


# ---------------------------------------------------------------------------
# Annotations (§10) — presentation metadata warns, it never fails a document
# ---------------------------------------------------------------------------


def test_unknown_concept_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("> format: mdty\n> version: 1.0\n> @ui.nope\n\n# T\n\n| a: int |\n|--------|\n| 1      |\n")
    issues = validate(doc)
    assert [i.severity for i in issues] == ["warning"]
    assert "unknown concept @ui.nope" in issues[0].message


def test_bad_enum_argument_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("# T\n\n| a: bool @ui.check(tone=loud) |\n|---|\n| true |\n")
    issues = validate(doc)
    assert any("tone='loud'" in i.message and "expected one of" in i.message for i in issues)


def test_unknown_argument_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("# T\n\n| a: bool @ui.check(color=red) |\n|---|\n| true |\n")
    issues = validate(doc)
    assert any("unknown argument 'color'" in i.message for i in issues)


def test_missing_required_argument_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("> @ui.table(rollup=union)\n\n# T\n\n| year: int |\n|---|\n| 2011 |\n")
    issues = validate(doc)
    assert any("missing required argument 'group'" in i.message for i in issues)


def test_known_arguments_validate_clean():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse(
        "> format: mdty\n> version: 1.0\n> @ui.table(group=year)\n\n"
        "# T\n\n| year: int @css.color(value=2011, color=#d9480f) |\n|---|\n| 2011 |\n"
    )
    assert validate(doc) == []


def test_taxonomy_can_be_injected():
    from bdutils_mdtyparse.language.parser import parse
    from bdutils_mdtyparse.vocabulary import build_taxonomy

    doc = parse("> format: mdty\n> version: 1.0\n> @acme.thing\n\n# T\n\n| a: int |\n|---|\n| 1 |\n")
    assert any("unknown concept" in i.message for i in validate(doc))
    from bdutils_mdtyparse.vocabulary import Concept

    taxonomy = build_taxonomy([("acme", Concept("acme.thing", "Thing"))])
    assert validate(doc, taxonomy=taxonomy) == []


# ---------------------------------------------------------------------------
# Blocks (§10) — components bound to data
# ---------------------------------------------------------------------------


def test_valid_timeline_block_validates_clean():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse(
        "# T\n\n| year: int | simd: bool @ui.check |\n|---|---|\n| 2013 | true |\n\n```timeline\nx: year\n```\n"
    )
    assert validate(doc) == []


def test_unknown_block_type_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse(
        "> format: mdty\n> version: 1.0\n\n# T\n\n| a: int |\n|---|\n| 1 |\n\n```nope\nx: a\n```\n"
    )  # under the 1.0 rule every block-id-shaped fence is a block
    issues = validate(doc)
    assert [i.severity for i in issues] == ["warning"]
    assert "unknown block type 'nope'" in issues[0].message


def test_block_property_that_names_no_column_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("# T\n\n| year: int |\n|---|\n| 2013 |\n\n```timeline\nx: nope\n```\n")
    assert any("no such column" in i.message for i in validate(doc))


def test_block_unknown_property_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse(
        "# T\n\n| year: int | simd: bool @ui.check |\n|---|---|\n| 2013 | true |\n\n```timeline\nx: year\ncolour: red\n```\n"
    )
    assert any("unknown property 'colour'" in i.message for i in validate(doc))


def test_block_missing_required_property_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("# T\n\n| year: int |\n|---|\n| 2013 |\n\n```timeline\nmarker: year\n```\n")
    assert any("missing required property 'x'" in i.message for i in validate(doc))


def test_annotation_column_argument_that_names_no_column_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("> @ui.table(group=nope)\n\n# T\n\n| year: int |\n|---|\n| 2013 |\n")
    assert any("no such column" in i.message for i in validate(doc))


# ---------------------------------------------------------------------------
# Concepts against the data (§10.1, LC-P5) — the binding vs the shape it reads
# ---------------------------------------------------------------------------


def test_the_data_shape_checks_are_quiet_when_the_bindings_fit():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse(
        "> format: mdty\n> version: 1.0\n\n"
        "# T\n\n"
        "> @ui.cards(title=name, icon=badge, media=shot)\n\n"
        "| name: str | badge: str | shot: embed(svg) | year: int | simd: bool @ui.check |\n"
        "|-----------|-------------|------------------|-----------|---------------------|\n"
        "| Milestone | rocket      | <svg/>           | 2013      | true                |\n"
        "\n```timeline\nx: year\nlanes: simd\n```\n"
        "\n```chart-bar\nx: name\ny: year\n```\n"
    )
    assert validate(doc) == []


def test_a_chart_series_that_is_not_numeric_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("# T\n\n| label: str |\n|---|\n| a |\n\n```chart-bar\nx: label\ny: label\n```\n")
    issues = validate(doc)
    assert any(
        i.code == "mdty.binding.column_type" and "needs numeric (int or float), got str" in i.message
        for i in issues
    )


def test_a_slide_fragment_that_is_not_bool_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse(
        "# T\n\n| title: str | step: str |\n|---|---|\n| a | one |\n\n"
        "```slides\ntitle: title\nfragment: step\n```\n"
    )
    assert any(
        i.code == "mdty.binding.column_type" and "needs a bool, got str" in i.message for i in validate(doc)
    )


def test_a_card_media_column_that_is_not_an_embed_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse(
        "> format: mdty\n> version: 1.0\n\n# T\n\n> @ui.cards(title=name, media=shot)\n\n"
        "| name: str | shot: str |\n|-----------|-----------|\n| a | b.png |\n"
    )
    assert any(
        i.code == "mdty.binding.column_type" and "needs an embed(<syntax>), got str" in i.message
        for i in validate(doc)
    )


def test_ui_check_on_a_non_bool_column_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("# T\n\n| kind: enum(note\\|call) @ui.check |\n|---|\n| note |\n")
    assert any(
        i.code == "mdty.binding.column_type" and "@ui.check — needs a bool, got enum" in i.message
        for i in validate(doc)
    )


def test_a_timeline_lane_that_is_not_a_check_column_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse(
        "# T\n\n| year: int | arch: str | simd: bool @ui.check |\n|---|---|---|\n| 2013 | x86 | true |\n\n"
        "```timeline\nx: year\nlanes: simd,arch\n```\n"
    )
    lanes = [i for i in validate(doc) if i.code == "mdty.binding.column_type"]
    assert len(lanes) == 1  # simd serves; only arch is reported
    assert "property lanes='simd,arch' — needs a bool, got str" in lanes[0].message


def test_an_array_column_cannot_serve_a_single_value_binding():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("# T\n\n| label: str | ys: int |\n|---|---|\n| a | 1 |\n")
    assert validate(doc) == []  # nothing bound — the array rule is exercised below
    bound = parse(
        "# T\n\n| label: str | ys: int[] |\n|---|---|\n| a | 1, 2 |\n\n```chart-bar\nx: label\ny: ys\n```\n"
    )
    assert any("needs one value per row, got the array column int[]" in i.message for i in validate(bound))


def test_a_marker_value_that_occurs_in_no_row_is_a_warning():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("# T\n\n| arch: str @ui.marker(value=arm64, shape=square) |\n|---|\n| x86 |\n| arm |\n")
    issues = [i for i in validate(doc) if i.code == "mdty.annotation.value_unused"]
    assert len(issues) == 1
    assert "value 'arm64' occurs in no row of 'arch'" in issues[0].message
    assert "'arm'" in issues[0].message and "'x86'" in issues[0].message


def test_a_value_the_enum_declares_is_not_reported_even_when_unused():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("# T\n\n| arch: enum(x86\\|arm) @ui.marker(value=arm, shape=square) |\n|---|\n| x86 |\n")
    assert validate(doc) == []


def test_a_bound_glyph_column_is_checked_for_known_names():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse(
        "> format: mdty\n> version: 1.0\n\n# T\n\n```cards\ntitle: name\nicon: badge\n```\n\n"
        "| name: str | badge: str |\n|-----------|-------------|\n| a | rokcet |\n"
    )
    unknown = [i for i in validate(doc) if i.code == "mdty.glyph.unknown"]
    assert len(unknown) == 1
    assert "[block cards] icon column 'badge' value 'rokcet'" in unknown[0].message


def test_a_bound_glyph_column_is_reported_once_when_also_annotated():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse(
        "> format: mdty\n> version: 1.0\n\n# T\n\n```cards\ntitle: name\nicon: badge\n```\n\n"
        "| name: str | badge: str @ui.icon |\n|-----------|---------------------|\n| a | rokcet |\n"
    )
    assert len([i for i in validate(doc) if i.code == "mdty.glyph.unknown"]) == 1


def test_a_lanes_argument_checks_every_name_it_lists():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse(
        '> format: mdty\n> version: 1.0\n\n# T\n\n> @ui.timeline(x=year, lanes="simd,arch")\n\n'
        "| year: int | simd: bool @ui.check | arch: str |\n|---|---|---|\n| 2013 | true | x86 |\n"
    )
    issues = validate(doc)
    assert not any("no such column" in i.message for i in issues)  # both names resolve
    assert any(
        i.code == "mdty.binding.column_type"
        and "argument lanes='simd,arch' — needs a bool, got str" in i.message
        for i in issues
    )


def test_a_broken_regex_is_reported_once_not_per_row():
    """A typo'd pattern must not read as \"every cell is wrong\"."""
    from bdutils_mdtyparse.language.parser import parse

    # Balanced brackets (so it *parses*), unbalanced group (so it cannot compile).
    doc = parse("# T\n\n| code: str [a(b] |\n|---|\n| aa |\n| bb |\n")
    issues = validate(doc)
    broken = [issue for issue in issues if "invalid regex constraint" in issue.message]
    assert len(broken) == 1
    assert broken[0].severity == "warning"
    assert broken[0].column == "code"


# ── Hardened metadata rules (§5.2) ──────────────────────────────────────────


def test_a_malformed_count_is_kept_and_reported():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("> format: mdty\n> version: 1.0\n> count: two\n\n# T\n\n| a: int |\n|---|\n| 1 |\n")
    meta = doc.datasets[0].metadata
    assert meta is not None
    assert meta.count is None
    assert meta.extra["count"] == "two"
    findings = [i for i in validate(doc) if "count" in i.message]
    assert len(findings) == 1
    assert findings[0].severity == "warning"


def test_a_malformed_required_is_kept_and_reported():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("> format: mdty\n> version: 1.0\n> required: maybe\n\n# T\n\n| a: int |\n|---|\n| 1 |\n")
    meta = doc.datasets[0].metadata
    assert meta is not None
    assert meta.required is None
    assert meta.extra["required"] == "maybe"
    assert any(i.severity == "warning" and "required" in i.message for i in validate(doc))


def test_duplicate_dataset_names_are_reported():
    from bdutils_mdtyparse.language.parser import parse

    doc = parse("# T\n\n| a: int |\n|---|\n| 1 |\n\n# T\n\n| b: int |\n|---|\n| 2 |\n")
    assert any("duplicate dataset name" in i.message for i in validate(doc))


def test_an_empty_array_element_follows_the_cell_rules():
    from bdutils_mdtyparse.language.parser import parse

    # `a, , b` — the middle element is MISSING, so a required element type
    # reports it exactly like an empty cell (§4.6).
    doc = parse("# T\n\n| tags: str[] |\n|---|\n| a, , b |\n")
    issues = [i for i in validate(doc) if "empty array element" in i.message]
    assert len(issues) == 1
    assert issues[0].severity == "error"

    optional = parse("# T\n\n| tags: str[]? |\n|---|\n| a, , b |\n")
    assert validate(optional) == []
