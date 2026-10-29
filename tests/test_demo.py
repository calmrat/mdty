"""The demo export rebuilds every example into ``examples/_demo/`` (§10.13)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from bdutils_mdtyparse.exceptions import MdtyError
from bdutils_mdtyparse.tools.demo import (
    ALL_TARGETS,
    DOCUMENT_TARGETS,
    STATIC_TARGETS,
    available_targets,
    exports_for,
    find_examples,
    rebuild,
    target,
)

EXAMPLES = Path(__file__).parent.parent / "examples"


def test_the_static_targets_are_all_available():
    for name in STATIC_TARGETS:
        assert name in available_targets()


def test_exports_cover_every_target_once():
    directories = [exports_for(name) for name in ALL_TARGETS]
    assert len({directory for directory, _ in directories}) == len(ALL_TARGETS)


def test_an_unknown_target_is_refused():
    with pytest.raises(MdtyError, match="unknown target"):
        exports_for("nope")


def test_an_index_is_written_in_the_target_type_or_the_markdown_baseline():
    """``Target.index``: its own type when the format can link, else ``.md``."""
    assert target("html").index == "index.html"
    assert target("md").index == "index.md"
    for name in ("mdty", "reveal", "json", "csv", "pdf", "docx", "xlsx"):
        assert target(name).links is False
        assert target(name).index == "index.md"


def test_the_demo_tree_is_generated_and_indexed(tmp_path):
    written = rebuild(examples=EXAMPLES, out=tmp_path, targets=("html", "md"), only=("basics/*",))
    assert {export.target for export in written} == {"html", "md"}
    assert (tmp_path / "html" / "basics" / "first-table.html").exists()
    assert (tmp_path / "md" / "basics" / "first-table.md").exists()
    # The html mirror keeps the source beside the page and copies the index,
    # which is what the gallery's relative card links resolve to.
    assert (tmp_path / "html" / "basics" / "first-table.mdty").exists()
    assert (tmp_path / "html" / "README.md").read_text(encoding="utf-8").startswith("# Examples")
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert {entry["target"] for entry in manifest} == {"html", "md"}
    assert all(entry["bytes"] > 0 for entry in manifest)
    assert (tmp_path / "README.md").read_text(encoding="utf-8").startswith("# Demo export")


def test_the_html_index_links_every_child(tmp_path):
    """The html index is a rendered page whose cards link the children."""
    rebuild(examples=EXAMPLES, out=tmp_path, targets=("html",), only=("basics/*",))
    index = (tmp_path / "html" / "index.html").read_text(encoding="utf-8")
    hrefs = set(re.findall(r'<a class="card" href="([^"]+)"', index))
    assert hrefs == {"basics/first-table.html", "basics/inventory.html", "basics/relationships.html"}
    for href in hrefs:
        assert (tmp_path / "html" / href).exists()
    assert index.startswith("<!doctype html>")


def test_every_other_target_gets_the_markdown_baseline_index(tmp_path):
    rebuild(examples=EXAMPLES, out=tmp_path, targets=("json",), only=("charts/*",))
    index = (tmp_path / "json" / "index.md").read_text(encoding="utf-8")
    assert index.startswith("# json export")
    assert "cannot hyperlink a sibling file" in index
    assert "](charts/kpi-dashboard.json)" in index
    assert not (tmp_path / "json" / "index.json").exists()


def test_a_rebuild_is_idempotent_and_clean_removes_stale_files(tmp_path):
    rebuild(examples=EXAMPLES, out=tmp_path, targets=("json",), only=("charts/*",))
    (tmp_path / "json" / "stale.json").write_text("{}", encoding="utf-8")
    rebuild(examples=EXAMPLES, out=tmp_path, targets=("json",), only=("charts/*",), clean=True)
    assert not (tmp_path / "json" / "stale.json").exists()


def test_only_filters_by_glob():
    everything = find_examples(EXAMPLES)
    basics = find_examples(EXAMPLES, ["basics/*"])
    assert basics and set(basics) < set(everything)
    assert find_examples(EXAMPLES, ["nope/*"]) == []


def test_the_document_targets_are_opt_in():
    assert set(DOCUMENT_TARGETS).isdisjoint(STATIC_TARGETS)
