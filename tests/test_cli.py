"""Tests for the mdty CLI (via typer CliRunner)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from bdutils_mdtyparse.cli.app import app

# The whole module drives the in-process Typer app (its import alone is ~1 s): integration tier.
# It is also listed in `bdutils_integration_paths`, so the default lane never imports it.
pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).parent / "fixtures"
runner = CliRunner()


def test_parse_command():
    result = runner.invoke(app, ["parse", str(FIXTURES / "contacts.mdty")])
    assert result.exit_code == 0
    assert "Contacts" in result.stdout


def test_validate_ok():
    result = runner.invoke(app, ["validate", str(FIXTURES / "contacts.mdty")])
    assert result.exit_code == 0
    assert "OK" in result.stdout


def test_validate_error_exit():
    result = runner.invoke(app, ["validate", str(FIXTURES / "relationships.mdty")])
    assert result.exit_code == 1
    assert "not found in Organizations.id" in result.stdout


def test_to_json():
    result = runner.invoke(app, ["to-json", str(FIXTURES / "contacts.mdty")])
    assert result.exit_code == 0
    assert '"name": "Contacts"' in result.stdout


def test_info():
    result = runner.invoke(app, ["info", str(FIXTURES / "contacts.mdty")])
    assert result.exit_code == 0
    assert "id: int" in result.stdout


def test_missing_file_error():
    result = runner.invoke(app, ["parse", str(FIXTURES / "nope.mdty")])
    assert result.exit_code == 1
    assert "File error:" in result.stdout


def test_parse_prints_annotations():
    result = runner.invoke(app, ["parse", str(FIXTURES / "timeline.mdty")])
    assert result.exit_code == 0
    assert "@ui.table" in result.stdout


def test_convert_html_to_stdout():
    result = runner.invoke(app, ["convert", str(FIXTURES / "timeline.mdty"), "--to", "html"])
    assert result.exit_code == 0
    assert "<svg" in result.stdout


def test_convert_md_keep_types():
    result = runner.invoke(app, ["convert", str(FIXTURES / "timeline.mdty"), "--to", "md", "--keep-types"])
    assert result.exit_code == 0
    assert "| year: int [2011..2015] |" in result.stdout


def test_convert_to_file(tmp_path):
    out = tmp_path / "timeline.html"
    result = runner.invoke(
        app, ["convert", str(FIXTURES / "timeline.mdty"), "--to", "html", "--out", str(out)]
    )
    assert result.exit_code == 0
    assert "wrote" in result.stdout
    assert "<svg" in out.read_text(encoding="utf-8")


def test_convert_unknown_target():
    result = runner.invoke(app, ["convert", str(FIXTURES / "timeline.mdty"), "--to", "nonsense"])
    assert result.exit_code == 1
    assert "Conversion error:" in result.stdout
    # Rich wraps long messages — assert the parts, not the line.
    assert "unknown target or syntax 'nonsense'" in result.stdout
    assert "converters:" in result.stdout


def test_convert_resolves_a_declared_syntax_without_converter():
    result = runner.invoke(app, ["convert", str(FIXTURES / "timeline.mdty"), "--to", "txt"])
    assert result.exit_code == 1
    assert "is declared, but no installed" in result.stdout


def test_convert_resolves_target_by_extension():
    result = runner.invoke(app, ["convert", str(FIXTURES / "timeline.mdty"), "--to", ".html"])
    assert result.exit_code == 0
    assert "<svg" in result.stdout


def test_syntaxes_list():
    result = runner.invoke(app, ["syntaxes", "list"])
    assert result.exit_code == 0
    # Rich wraps long cells — assert the fragments, not the whole token.
    assert "markdown" in result.stdout
    assert "pdf" in result.stdout
    assert "mdty.docs" in result.stdout


def test_syntaxes_show_by_mime():
    result = runner.invoke(app, ["syntaxes", "show", "text/html"])
    assert result.exit_code == 0
    assert "html" in result.stdout


def test_syntaxes_show_unknown():
    result = runner.invoke(app, ["syntaxes", "show", "nope"])
    assert result.exit_code == 1
    assert "unknown syntax" in result.stdout


def test_blocks_list():
    result = runner.invoke(app, ["blocks", "list"])
    assert result.exit_code == 0
    assert "timeline" in result.stdout
    assert "x*" in result.stdout


def test_blocks_show():
    result = runner.invoke(app, ["blocks", "show", "timeline"])
    assert result.exit_code == 0
    assert "property x" in result.stdout
    assert "renders in target 'html'" in result.stdout


def test_parse_prints_blocks():
    result = runner.invoke(app, ["parse", str(FIXTURES / "timeline.mdty")])
    assert result.exit_code == 0
    assert "block timeline" in result.stdout


def test_parse_prints_embeds():
    result = runner.invoke(app, ["parse", str(FIXTURES / "embeds.mdty")])
    assert result.exit_code == 0
    assert "embed mermaid (text, none, fence" in result.stdout
    assert "embed mermaid (base64, gzip, fence" in result.stdout


def test_validate_embeds_fixture_is_clean():
    result = runner.invoke(app, ["validate", str(FIXTURES / "embeds.mdty")])
    assert result.exit_code == 0
    assert "OK" in result.stdout


def test_convert_embeds_fixture_to_html_embeds_the_svg():
    result = runner.invoke(app, ["convert", str(FIXTURES / "embeds.mdty"), "--to", "html"])
    assert result.exit_code == 0
    assert "<circle" in result.stdout
    assert 'class="mermaid"' in result.stdout


def test_templates_list():
    result = runner.invoke(app, ["templates", "list", str(FIXTURES / "templates.mdty")])
    assert result.exit_code == 0
    assert "reading" in result.stdout
    assert "Readings" in result.stdout  # extended-by column


def test_templates_show():
    result = runner.invoke(app, ["templates", "show", str(FIXTURES / "templates.mdty"), "reading"])
    assert result.exit_code == 0
    assert "merge=merge" in result.stdout
    assert "extends=event" in result.stdout
    assert "Reading" in result.stdout


def test_templates_show_unknown():
    result = runner.invoke(app, ["templates", "show", str(FIXTURES / "templates.mdty"), "nope"])
    assert result.exit_code == 1
    assert "unknown template" in result.stdout


def test_parse_shows_template_usage():
    result = runner.invoke(app, ["parse", str(FIXTURES / "templates.mdty")])
    assert result.exit_code == 0
    assert "template=reading" in result.stdout


def test_info_shows_column_origin():
    result = runner.invoke(app, ["info", str(FIXTURES / "templates.mdty")])
    assert result.exit_code == 0
    assert "(reading)" in result.stdout


def test_concepts_tree():
    result = runner.invoke(app, ["concepts", "tree", "--domain", "ui"])
    assert result.exit_code == 0
    assert "ui.check" in result.stdout


def test_concepts_search():
    result = runner.invoke(app, ["concepts", "search", "timeline"])
    assert result.exit_code == 0
    assert "ui.timeline" in result.stdout


def test_concepts_show():
    result = runner.invoke(app, ["concepts", "show", "ui.check"])
    assert result.exit_code == 0
    assert "arg glyph" in result.stdout
    assert "mdty.web" in result.stdout


def test_concepts_show_unknown():
    result = runner.invoke(app, ["concepts", "show", "ui.nope"])
    assert result.exit_code == 1
    assert "unknown concept" in result.stdout


def test_plugins_list():
    result = runner.invoke(app, ["plugins", "list"])
    assert result.exit_code == 0
    assert "mdty.web" in result.stdout
    assert "html" in result.stdout
    assert ">=1.0" in result.stdout  # protocol ranges are part of the listing
    assert "==1.1.0" in result.stdout  # mdty.web pins the revision it renders


def test_plugins_info_shows_protocol_support():
    result = runner.invoke(app, ["plugins", "info", "mdty.web"])
    assert result.exit_code == 0
    assert "protocol support: ==1.1.0" in result.stdout
    assert "implements 1.1.0" in result.stdout


def test_version_command():
    from bdutils_mdtyparse.protocol import PROTOCOL_VERSION

    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "mdtyparse" in result.stdout
    assert f"protocol: {PROTOCOL_VERSION}" in result.stdout
    assert "mdty.core 1.0 (protocol >=1.0)" in result.stdout
    assert f"mdty.web 1.0 (protocol =={PROTOCOL_VERSION})" in result.stdout


def test_convert_to_mdty_round_trips_through_the_cli(tmp_path):
    out = tmp_path / "timeline.mdty"
    result = runner.invoke(
        app, ["convert", str(FIXTURES / "timeline.mdty"), "--to", "mdty", "--out", str(out)]
    )
    assert result.exit_code == 0
    written = out.read_text(encoding="utf-8")
    assert written.startswith("> format: mdty\n> version: 1.0\n")
    assert runner.invoke(app, ["validate", str(out)]).exit_code == 0


def test_plugins_info():
    result = runner.invoke(app, ["plugins", "info", "mdty.web"])
    assert result.exit_code == 0
    assert "HTML/CSS/UI/UX" in result.stdout


def test_plugins_info_unknown():
    result = runner.invoke(app, ["plugins", "info", "nope"])
    assert result.exit_code == 1
    assert "unknown plugin" in result.stdout


# ── source positions (additive: the text output is exactly what it was) ──────


def _write(tmp_path: Path, text: str, name: str = "doc.mdty") -> str:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_validate_json_ok_pins_the_payload():
    result = runner.invoke(app, ["validate", str(FIXTURES / "contacts.mdty"), "--json"])
    assert result.exit_code == 0
    assert json.loads(result.stdout) == {"ok": True, "error": None, "issues": []}


def test_validate_json_pins_issue_fields_and_exit_code():
    result = runner.invoke(app, ["validate", "--json", str(FIXTURES / "relationships.mdty")])
    assert result.exit_code == 1
    assert json.loads(result.stdout) == {
        "ok": False,
        "error": None,
        "issues": [
            {
                "severity": "error",
                "code": "mdty.fk.value",
                "dataset": "Contacts",
                "column": "org_id",
                "row": 1,
                "line": 15,
                "col": 25,
                "end_line": None,
                "end_col": None,
                "source": None,
                "message": "value 99 not found in Organizations.id",
            }
        ],
    }


def test_validate_json_warnings_alone_are_ok(tmp_path):
    path = _write(tmp_path, "> format: mdty\n> version: 1.0\n> count: 7\n\n# T\n| a: int |\n|---|\n| 1 |\n")
    result = runner.invoke(app, ["validate", path, "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert [(i["severity"], i["line"], i["col"]) for i in payload["issues"]] == [("warning", 3, None)]


def test_validate_json_reports_a_parse_error_with_its_position(tmp_path):
    path = _write(tmp_path, "# T\n| a: int |\n|---|\n| xyz |\n")
    result = runner.invoke(app, ["validate", path, "--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout) == {
        "ok": False,
        "error": {
            "kind": "MdtyTypeError",
            "message": "invalid int literal 'xyz': invalid literal for int() with base 10: 'xyz'",
            "line": 4,
            "column": 3,
            "code": "mdty.type.syntax",
        },
        "issues": [],
    }


def test_validate_json_reports_a_missing_file_without_a_position():
    result = runner.invoke(app, ["validate", str(FIXTURES / "nope.mdty"), "--json"])
    assert result.exit_code == 1
    error = json.loads(result.stdout)["error"]
    assert (error["kind"], error["line"], error["column"]) == ("MdtyFileError", None, None)
    assert error["code"] is None  # a file error carries no stable code family


def test_text_validate_output_is_unchanged_by_positions():
    result = runner.invoke(app, ["validate", str(FIXTURES / "relationships.mdty")])
    assert result.exit_code == 1
    assert result.stdout == "error value 99 not found in Organizations.id\n"


def test_text_parse_error_is_still_one_red_line_without_a_position_suffix(tmp_path):
    result = runner.invoke(app, ["validate", _write(tmp_path, "# T\n| a: int |\n|---|\n| xyz |\n")])
    assert result.exit_code == 1
    assert result.stdout.startswith("Type error: invalid int literal 'xyz'")
    assert "line" not in result.stdout.replace("invalid literal", "")


def test_to_json_output_has_no_position_keys():
    def keys(node: object) -> set[str]:
        if isinstance(node, dict):
            return set(node) | {k for v in node.values() for k in keys(v)}
        if isinstance(node, list):
            return {k for v in node for k in keys(v)}
        return set()

    result = runner.invoke(app, ["to-json", str(FIXTURES / "timeline.mdty")])
    assert result.exit_code == 0
    assert not keys(json.loads(result.stdout)) & {"line", "col", "column_no", "row_positions", "key_lines"}


# ── lint ───────────────────────────────────────────────────────────────────


def test_lint_clean_document():
    result = runner.invoke(app, ["lint", str(FIXTURES / "contacts.mdty")])
    assert result.exit_code == 0
    assert "OK" in result.stdout


def test_lint_reports_source_and_rendered_findings(tmp_path):
    """An embed(html) payload carrying a script is flagged twice: the source
    rule sees the payload, and the html target's own fragment is linted after
    the render — where the payload really did get inlined."""
    path = _write(
        tmp_path,
        "> format: mdty\n> version: 1.0\n\n# T\n| a: str |\n|---|\n| x |\n\n"
        "```embed(html)\n<script>alert(1)</script>\n```\n",
    )
    result = runner.invoke(app, ["lint", path])
    assert result.exit_code == 1
    assert "mdty.security.inline_embed" in result.stdout
    assert "mdty.security.script" in result.stdout
    assert "html.script.present" in result.stdout


def test_lint_strict_promotes_warnings(tmp_path):
    """A link to an anchor nothing declares is a links warning at review — exit 0 by
    default (the report carries no error grade), exit 1 with --strict."""
    path = _write(tmp_path, "> format: mdty\n> version: 1.0\n\n# T\n\nSee [x](#nope) here.\n")
    assert runner.invoke(app, ["lint", path]).exit_code == 0
    assert runner.invoke(app, ["lint", path, "--strict"]).exit_code == 1


def test_lint_json_carries_the_shared_report(tmp_path):
    path = _write(
        tmp_path, "> format: mdty\n> version: 1.0\n\n# T\n| a: str |\n|---|\n| <script>x</script> |\n"
    )
    result = runner.invoke(app, ["lint", path, "--json"])
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert (payload["kind"], payload["level"]) == ("screen", "review")
    assert payload["engine_version"].startswith("mdty.")
    assert isinstance(payload["check_set_version"], int)
    finding = payload["findings"][0]
    assert finding["label"] == "mdty.security.script"
    assert (finding["group"], finding["severity"]) == ("safety", "error")
    assert finding["where"]["location"] == "T" and finding["where"]["line"] == 7
    assert payload["checked"] == {"source": True, "rendered_html": True}


def test_lint_json_grade_follows_the_level(tmp_path):
    """The same document: info at draft, error at ci — the level's grade, which is what a gate reads."""
    path = _write(tmp_path, "> format: mdty\n> version: 1.0\n\n# T\n\nSee [x](#nope) here.\n")
    draft = json.loads(runner.invoke(app, ["lint", path, "--json", "--level", "draft"]).stdout)
    assert draft["findings"][0]["severity"] == "info"
    ci = runner.invoke(app, ["lint", path, "--json", "--level", "ci"])
    assert ci.exit_code == 1
    assert json.loads(ci.stdout)["findings"][0]["severity"] == "error"


def test_lint_groups_narrow_the_report(tmp_path):
    """--groups keeps only the named policy groups; a misspelt one is a usage error, never a silent pass."""
    path = _write(tmp_path, "> format: mdty\n> version: 1.0\n\n# T\n\nSee [x](#nope) here.\n")
    kept = json.loads(runner.invoke(app, ["lint", path, "--json", "--groups", "links"]).stdout)
    assert [f["label"] for f in kept["findings"]] == ["mdty.link.anchor"]
    dropped = json.loads(runner.invoke(app, ["lint", path, "--json", "--groups", "theme"]).stdout)
    assert dropped["findings"] == []
    assert runner.invoke(app, ["lint", path, "--groups", "nope"]).exit_code == 2


def test_lint_compat_passes_unchanged_and_fails_on_drift(tmp_path):
    """--compat answers one question: did today's verdict change since the artifact was recorded?"""
    path = _write(tmp_path, "> format: mdty\n> version: 1.0\n\n# T\n| a: str |\n|---|\n| hello |\n")
    stored = tmp_path / "report.json"
    stored.write_text(runner.invoke(app, ["lint", path, "--json"]).stdout, encoding="utf-8")
    assert runner.invoke(app, ["lint", path, "--compat", str(stored)]).exit_code == 0
    Path(path).write_text(
        "> format: mdty\n> version: 1.0\n\n# T\n| a: str |\n|---|\n| <script>x</script> |\n",
        encoding="utf-8",
    )
    drifted = runner.invoke(app, ["lint", path, "--compat", str(stored)])
    assert drifted.exit_code == 1
    assert "mdty.security.script" in drifted.stdout
    missing = runner.invoke(app, ["lint", path, "--compat", str(tmp_path / "absent.json")])
    assert missing.exit_code == 2


def test_lint_no_html_skips_the_render(tmp_path):
    path = _write(tmp_path, "> format: mdty\n> version: 1.0\n\n# T\n| a: str |\n|---|\n| hello |\n")
    result = runner.invoke(app, ["lint", path, "--no-html", "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["checked"] == {"source": True, "rendered_html": False}


def test_lint_json_reports_a_parse_error(tmp_path):
    """A file that cannot be parsed is the same report shape: one finding, the failure's own label."""
    result = runner.invoke(app, ["lint", _write(tmp_path, "# T\n| a: int |\n|---|\n| xyz |\n"), "--json"])
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    finding = payload["findings"][0]
    assert finding["label"] == "mdty.type.syntax"
    assert finding["params"]["kind"] == "MdtyTypeError"
    assert payload["checked"] == {"source": True, "rendered_html": False}


def test_kinds_list_show_and_schema():
    """The kinds surface mirrors syntaxes/blocks: what is declared, one in full, and a skeleton."""
    listed = runner.invoke(app, ["kinds", "list"])
    assert listed.exit_code == 0 and "generic" in listed.stdout
    assert runner.invoke(app, ["kinds", "show", "generic"]).exit_code == 0
    unknown = runner.invoke(app, ["kinds", "show", "nope"])
    assert unknown.exit_code == 1 and "unknown kind" in unknown.stdout
    schema = runner.invoke(app, ["kinds", "schema", "generic"])
    assert schema.exit_code == 0 and schema.stdout.startswith("> format: mdty")
    assert runner.invoke(app, ["kinds", "schema", "generic", "--to", "pdf"]).exit_code == 2


def test_validate_kind_checks_the_shape_it_is_given(tmp_path):
    """`validate --kind` names the shape to check; the document's own `kind:` needs a registry entry."""
    path = _write(
        tmp_path,
        "> format: mdty\n> version: 1.1\n> kind: meeting\n> kind_version: 9\n\n# T\n| a: str |\n|---|\n| x |\n",
    )
    declared = runner.invoke(app, ["validate", path])
    assert declared.exit_code == 0 and "unknown kind" in declared.stdout
    named = runner.invoke(app, ["validate", path, "--kind", "generic"])
    assert named.exit_code == 0
    assert named.stdout == "warning kind 'generic' is version 1, this document declares 9\n"
    bad = runner.invoke(app, ["validate", path, "--kind", "meeting"])
    assert bad.exit_code == 0 and "unknown kind 'meeting'" in bad.stdout


def test_expand_replaces_the_include_and_records_it(tmp_path):
    """`mdty expand` is the explicit fetch: the stored document keeps its include, the export does not."""
    (tmp_path / "base.mdty").write_text(
        "> format: mdty\n\n# Slots\n\n| name: str |\n| --- |\n| header |\n", encoding="utf-8"
    )
    page = _write(
        tmp_path,
        "> format: mdty\n> version: 1.1\n\n# Intro\n\nHello.\n\n"
        "```include(file:base.mdty, as=Header)\nnote: pinned\n```\n",
    )
    result = runner.invoke(app, ["expand", page, "--at", "2026-01-01", "--actor", "builder"])
    assert result.exit_code == 0
    assert "# Header" in result.stdout and "| header |" in result.stdout
    assert "mdty.provenance" in result.stdout and "| 1 | builder | imported | 2026-01-01" in result.stdout
    out = tmp_path / "expanded.mdty"
    assert runner.invoke(app, ["expand", page, "--at", "2026-01-01", "--out", str(out)]).exit_code == 0
    assert "# Header" in out.read_text(encoding="utf-8")
    payload = json.loads(runner.invoke(app, ["expand", page, "--at", "2026-01-01", "--json"]).stdout)
    assert [section["name"] for section in payload["sections"]] == ["Intro", "Header", "mdty.provenance"]
    host = "> format: mdty\n\n# Intro\n\n```include(doc:nope)\n```\n"
    missing = runner.invoke(app, ["expand", _write(tmp_path, host, "unresolved.mdty")])
    assert missing.exit_code == 1 and "no resolver answers" in missing.stdout


def test_format_checks_and_re_emits_canonical_text(tmp_path):
    canonical = "> format: mdty\n> version: 1.1\n\n# T\n\n| a: str |\n|---|\n| x |\n"
    good = _write(tmp_path, canonical)
    assert runner.invoke(app, ["format", good, "--check"]).exit_code == 0
    assert runner.invoke(app, ["format", good]).stdout == canonical
    rough = _write(tmp_path, "> format: mdty\n> version: 1.1\n\n# T\n| a: str |\n| --- |\n| x |\n")
    assert runner.invoke(app, ["format", rough, "--check"]).exit_code == 1
    out = tmp_path / "formatted.mdty"
    assert runner.invoke(app, ["format", rough, "--out", str(out)]).exit_code == 0
    assert out.read_text(encoding="utf-8") == canonical


def test_a_settings_value_the_environment_cannot_satisfy_is_a_clean_usage_error(tmp_path):
    """A misconfigured environment is a usage problem: one red line and exit 2, never a pydantic traceback."""
    result = runner.invoke(app, ["version"], env={"MDTY_LOGS_DIR": "/etc"})
    assert result.exit_code == 2
    assert "Configuration error:" in result.stdout  # one line, no pydantic essay
    assert "/etc" in result.stdout and "mdtyparse " not in result.stdout


def test_an_unknown_concept_status_is_a_usage_error():
    result = runner.invoke(app, ["concepts", "search", "--status", "bogus"])
    assert result.exit_code == 2 and "invalid status" in result.stdout


def test_the_concept_surface_reads_the_registry_not_only_the_built_in_packs():
    """`ui.chart*` comes from `mdty.charts` — a plugin, so the built-in taxonomy alone would miss it."""
    result = runner.invoke(app, ["concepts", "search", "chart"])
    assert result.exit_code == 0 and "ui.chart.line" in result.stdout
