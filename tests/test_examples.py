"""The shipped examples must stay parseable, valid and renderable.

``examples/`` is organised by category (see ``examples/README.md``):
``basics/`` teaches the core protocol, ``presentation/`` the resource layer
(themes, glyphs, layouts), ``charts/`` structured data as SVG, ``decks/``
the reveal target and ``structured/`` embeds plus the flagship
``structured/web/simd-crypto-timeline.mdty``; ``bundles/`` shows the platform's own
document shapes (a module unit, a template composition, a theme export).  The gallery is the hub (a card
per example), and the tests below keep both ends of that graph honest: if the
protocol changes, the sweep is what should fail first.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from bdutils_mdtyparse import parse_file, validate
from bdutils_mdtyparse.plugins import default_registry

EXAMPLES = Path(__file__).parent.parent / "examples"
EXAMPLE = EXAMPLES / "structured" / "web" / "simd-crypto-timeline.mdty"
GALLERY = EXAMPLES / "presentation" / "theme-gallery.mdty"
#: Authored examples only — ``examples/_demo/`` is generated (see demo.py).
EVERY_EXAMPLE = sorted(path for path in EXAMPLES.rglob("*.mdty") if "_demo" not in path.parts)


def test_example_parses_and_validates_clean():
    doc = parse_file(EXAMPLE)
    assert [ds.name for ds in doc.datasets] == ["Milestones", "Sources"]
    assert validate(doc) == []


def test_example_metadata_count_matches_rows():
    doc = parse_file(EXAMPLE)
    milestones = doc.datasets[0]
    assert milestones.metadata is not None
    assert milestones.metadata.count == len(milestones.rows) == 18


def test_example_annotations_are_parsed():
    milestones = parse_file(EXAMPLE).datasets[0]
    assert [a.concept for a in milestones.annotations] == [
        "ui.table",
        "ui.badge",
        "ui.details",
        "ui.tooltip",
    ]
    arch = milestones.column("arch")
    assert arch is not None
    assert {a.concept for a in arch.annotations} == {"css.color", "ui.marker", "ui.label", "ui.legend"}
    simd = milestones.column("simd")
    assert simd is not None
    assert simd.annotation("ui.check") is not None


def test_example_declares_a_timeline_block_bound_to_data():
    milestones = parse_file(EXAMPLE).datasets[0]
    assert [b.type for b in milestones.blocks] == ["timeline"]
    assert milestones.blocks[0].properties == {"x": "year", "marker": "arch"}


def test_example_renders_the_page_concepts():
    html = default_registry().convert(parse_file(EXAMPLE), "html")
    assert html.count('class="marker"') == 27  # one per changed feature
    assert html.count('class="badge"') == 6  # years with more than one change
    assert 'class="quiet"' in html  # 2010, 2012, 2014 … filled from [2010..2024]
    assert "Armv8.2-A" in html
    assert "x86 \u00b7 Arm" in html


# ---------------------------------------------------------------------------
# The whole examples tree
# ---------------------------------------------------------------------------


def test_there_are_examples_in_every_category():
    categories = {path.relative_to(EXAMPLES).parts[0] for path in EVERY_EXAMPLE}
    assert categories >= {"basics", "presentation", "charts", "decks", "structured", "bundles"}
    assert (EXAMPLES / "README.md").exists()


# ---------------------------------------------------------------------------
# The catalog graph
# ---------------------------------------------------------------------------


def test_the_gallery_cards_link_every_other_example():
    """The gallery is the hub: one card per example, plus the README index.

    The hrefs are relative to the *source* file, so the test resolves them the
    way a browser loading a page rendered in place would.
    """
    html = default_registry().convert(parse_file(GALLERY), "html")
    hrefs = re.findall(r'<a class="card" href="([^"]+)"', html)
    assert hrefs, "the gallery must render its catalog as linked cards"
    targets = {(GALLERY.parent / href).resolve() for href in hrefs}
    expected = {path.resolve() for path in EVERY_EXAMPLE if path != GALLERY}
    expected.add((EXAMPLES / "README.md").resolve())
    assert targets == expected


def test_the_readme_indexes_every_example():
    text = (EXAMPLES / "README.md").read_text(encoding="utf-8")
    targets = {(EXAMPLES / match).resolve() for match in re.findall(r"\]\(([^)]+\.md(?:ty)?)\)", text)}
    assert {path for path in targets if not path.exists()} == set()
    assert {path.resolve() for path in EVERY_EXAMPLE} <= targets


def test_a_rendered_page_never_uses_an_undefined_variable():
    """Static output audit: every ``var(--mdty-…)`` a page uses is defined in it.

    The theme emits the tokens and the stylesheet consumes them, so this
    catches both halves at once — a token a theme forgets and a rule that
    invents one (``--mdty-cols`` is the structural one, defined in ``:root``).
    """
    registry = default_registry()
    for path in EVERY_EXAMPLE:
        html = registry.convert(parse_file(path), "html")
        defined = set(re.findall(r"(--mdty-[a-z-]+)\s*:", html))
        used = set(re.findall(r"var\((--mdty-[a-z-]+)", html))
        assert used <= defined, f"{path.name}: {sorted(used - defined)}"


def test_every_example_rewrites_to_a_clean_canonical_file(tmp_path):
    """``--to mdty`` is a contract: the canonical form re-validates clean.

    This is the output check that catches a writer expanding what the parser
    reads as a redeclaration (inherited template columns) or emitting a table
    for a section that has none (fenced-only sections) — both real bugs the
    demo export surfaced.
    """
    registry = default_registry()
    for path in EVERY_EXAMPLE:
        target = tmp_path / path.relative_to(EXAMPLES)
        target.parent.mkdir(parents=True, exist_ok=True)
        canonical = registry.convert(parse_file(path), "mdty")
        target.write_text(canonical, encoding="utf-8")
        issues = validate(parse_file(target))
        assert [issue.message for issue in issues] == [], path.name
        # …and writing it again changes nothing (the canonical form is a fixed point).
        assert registry.convert(parse_file(target), "mdty") == canonical


@pytest.mark.parametrize("path", [pytest.param(p, id=str(p.relative_to(EXAMPLES))) for p in EVERY_EXAMPLE])
class TestEveryExample:
    """One contract per file: it parses, it validates clean, and it converts."""

    def test_validates_clean(self, path: Path):
        document = parse_file(path)
        issues = validate(document)
        assert [issue.message for issue in issues] == []

    def test_renders_text_targets(self, path: Path):
        registry = default_registry()
        document = parse_file(path)
        for target in ("html", "mdty", "md", "json", "csv", "reveal"):
            rendered = registry.convert(document, target)
            assert rendered, f"{target} produced nothing for {path.name}"

    def test_a_deck_carries_no_page_components(self, path: Path):
        """Cards and panes are page layout; a deck shows the data itself."""
        deck = default_registry().convert(parse_file(path), "reveal")
        assert 'class="slides"' in deck
        assert "mdty-cards" not in deck and "mdty-panes" not in deck


def test_example_extends_a_template():
    doc = parse_file(EXAMPLE)
    milestones = doc.datasets[0]
    assert milestones.metadata is not None
    assert milestones.metadata.template == "milestone"
    template = doc.templates["milestone"]
    assert [c.name for c in template.columns] == ["year", "arch", "title", "detail"]
    assert [a.concept for a in template.annotations] == ["ui.table", "ui.badge", "ui.details", "ui.tooltip"]
    assert milestones.column("year").origin == "milestone"  # bare name — inherited
    assert milestones.column("simd").origin is None  # declared by the dataset
    assert doc.template_notes == []


def test_example_markdown_output_keeps_no_type_annotations():
    text = default_registry().convert(parse_file(EXAMPLE), "md")
    assert "enum(" not in text
    assert "@ui." not in text
    assert "| Year | arch | Change | Detail |" in text
