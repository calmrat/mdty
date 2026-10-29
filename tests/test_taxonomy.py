"""Tests for the concept taxonomy — the indexed vocabulary."""

from __future__ import annotations

import pytest

from bdutils_mdtyparse.vocabulary import (
    Concept,
    ConceptStatus,
    Param,
    ParamKind,
    Taxonomy,
    check_concept_id,
    default_taxonomy,
)


def test_builtin_ids_are_valid_and_unique():
    taxonomy = default_taxonomy()
    assert len(taxonomy) > 100
    for concept in taxonomy:
        assert check_concept_id(concept.id) is None


def test_builtin_taxonomy_has_no_integrity_problems():
    assert default_taxonomy().check() == []


def test_domains():
    assert default_taxonomy().domains() == ("core", "css", "html", "ui", "ux")


def test_providers_record_the_owning_plugin():
    taxonomy = default_taxonomy()
    assert taxonomy.provider("core.scalar.int") == "mdty.core"
    assert taxonomy.provider("ui.check") == "mdty.web"
    assert taxonomy.provider("nope.nope") is None


def test_get_unknown_returns_none():
    assert default_taxonomy().get("ui.nope") is None


def test_concept_properties():
    concept = default_taxonomy().get("core.modifier.foreign-key")
    assert concept is not None
    assert concept.domain == "core"
    assert concept.name == "foreign-key"
    assert concept.parents == ("core.modifier",)


def test_children_and_roots():
    taxonomy = default_taxonomy()
    children = [c.id for c in taxonomy.children("core.scalar")]
    assert "core.scalar.int" in children
    roots = [c.id for c in taxonomy.roots(domain="ui")]
    assert "ui.table" in roots


def test_walk_visits_everything_once_and_is_deterministic():
    taxonomy = default_taxonomy()
    first = [(depth, concept.id) for depth, concept in taxonomy.walk()]
    second = [(depth, concept.id) for depth, concept in taxonomy.walk()]
    assert first == second
    ids = [concept_id for _, concept_id in first]
    assert len(ids) == len(set(ids)) == len(taxonomy)
    depth_of = {concept_id: depth for depth, concept_id in first}
    assert depth_of["ui.timeline.marker"] > depth_of["ui.timeline"]


def test_search_by_term_domain_and_status():
    taxonomy = default_taxonomy()
    assert any(c.id == "ui.timeline" for c in taxonomy.search("timeline"))
    assert all(c.domain == "css" for c in taxonomy.search("", domain="css"))
    assert taxonomy.search("timeline", domain="css") == []
    assert taxonomy.search("", domain="ux", status=ConceptStatus.STABLE)


def test_add_rejects_duplicate_id():
    taxonomy = Taxonomy()
    taxonomy.add(Concept("ui.check", "Check"))
    with pytest.raises(ValueError, match="duplicate concept id"):
        taxonomy.add(Concept("ui.check", "Check again"))


def test_add_rejects_malformed_id():
    taxonomy = Taxonomy()
    with pytest.raises(ValueError, match="invalid concept id"):
        taxonomy.add(Concept("check", "No domain"))


def test_check_reports_unresolved_links():
    taxonomy = Taxonomy()
    taxonomy.add(Concept("ui.thing", "Thing", parents=("ui.missing",), see_also=("ui.other",)))
    problems = taxonomy.check()
    assert any("unknown parent" in p for p in problems)
    assert any("unknown see-also" in p for p in problems)


def test_to_jsonable_includes_provider():
    index = {entry["id"]: entry for entry in default_taxonomy().to_jsonable()}
    assert index["ui.check"]["provider"] == "mdty.web"
    assert index["ui.check"]["domain"] == "ui"


@pytest.mark.parametrize(
    ("param", "value", "ok"),
    [
        (Param("shape", ParamKind.ENUM, choices=("circle", "square")), "circle", True),
        (Param("shape", ParamKind.ENUM, choices=("circle", "square")), "hexagon", False),
        (Param("year", ParamKind.INT), "-7", True),
        (Param("year", ParamKind.INT), "soon", False),
        (Param("flag", ParamKind.BOOL), "yes", True),
        (Param("flag", ParamKind.BOOL), "maybe", False),
    ],
)
def test_param_rejection(param, value, ok):
    assert (param.rejection(value) is None) is ok


def test_param_requires_a_value():
    param = Param("group", ParamKind.COLUMN, required=True)
    assert param.rejection("year") is None
    assert param.rejection("") is not None


# ── column roles (§10.1 — a binding against the data shape) ─────────────────


def test_a_role_is_only_declared_on_column_parameters():
    """A role judges the column a COLUMN-kind value names; on another kind it could never fire."""
    from bdutils_mdtyparse.plugins import default_registry

    registry = default_registry()
    params = [p for concept in registry.taxonomy for p in concept.params]
    params += [p for block in registry.blocks() for p in block.properties]
    misplaced = [p.name for p in params if p.role is not None and p.kind is not ParamKind.COLUMN]
    assert misplaced == []


def test_the_roles_the_builtins_declare_are_the_documented_ones():
    """The expectations are data: a chart series is numeric, a lane / fragment / check is bool, media is an embed."""
    from bdutils_mdtyparse.vocabulary import ColumnRole
    from bdutils_mdtyparse.vocabulary.catalog import (
        CARDS_PROPERTIES,
        CHART_PROPERTIES,
        PANES_PROPERTIES,
        SLIDES_PROPERTIES,
        TIMELINE_PROPERTIES,
    )

    def role(params, name):
        return next(p for p in params if p.name == name).role

    assert role(CHART_PROPERTIES, "y") is ColumnRole.NUMERIC
    assert role(CHART_PROPERTIES, "x") is None  # categories: any scalar
    assert role(TIMELINE_PROPERTIES, "lanes") is ColumnRole.BOOL
    assert role(SLIDES_PROPERTIES, "fragment") is ColumnRole.BOOL
    assert role(CARDS_PROPERTIES, "media") is ColumnRole.EMBED
    assert role(CARDS_PROPERTIES, "icon") is ColumnRole.GLYPH
    assert role(PANES_PROPERTIES, "icon") is ColumnRole.GLYPH
    assert default_taxonomy().get("ui.check").role is ColumnRole.BOOL
