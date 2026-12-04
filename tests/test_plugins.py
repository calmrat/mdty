"""Tests for the plugin registry and the built-in converters."""

from __future__ import annotations

from pathlib import Path

import pytest

from bdutils_mdtyparse.exceptions import MdtyConversionError
from bdutils_mdtyparse.language.models import Block
from bdutils_mdtyparse.language.parser import parse, parse_file
from bdutils_mdtyparse.language.writer import write_column
from bdutils_mdtyparse.plugins import (
    BlockType,
    ConvertOptions,
    PluginInfo,
    PluginRegistry,
    SimplePlugin,
    Syntax,
    SyntaxKind,
    default_registry,
)
from bdutils_mdtyparse.plugins.std import STD_PLUGINS
from bdutils_mdtyparse.vocabulary import Concept, Param, ParamKind

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture()
def contacts():
    return parse_file(FIXTURES / "contacts.mdty")


@pytest.fixture()
def timeline():
    return parse_file(FIXTURES / "timeline.mdty")


STD_TARGETS = {
    "mdty": "mdty.core",
    "json": "mdty.data",
    "csv": "mdty.data",
    "md": "mdty.markdown",
    "html": "mdty.web",
    "reveal": "mdty.reveal",
}


def test_standard_plugins_and_the_targets_they_own():
    """The registry's world: a minimal core, then the standard packs.

    The suite's process-wide registry holds the standard packs only (``tests/conftest.py``: loading the entry-point
    group costs ~0.8 G instructions and depends on what is installed); the registry a host really gets, publishers
    included, is checked by ``test_load_entry_points_registers_what_the_workspace_publishes``.
    """
    registry = default_registry()
    assert [p.info.id for p in registry.plugins()] == [plugin.info.id for plugin in STD_PLUGINS]
    assert registry.targets() == STD_TARGETS
    assert registry.problems() == []


def test_core_owns_nothing_but_the_format():
    """The core pack is the protocol's minimum: the mdty syntax and its writer.

    Everything else — data serializations, targets, resources, components — is
    a plugin, so a change that is not about the format cannot land in core
    without failing here first.
    """
    from bdutils_mdtyparse.plugins.core import PLUGIN as core

    assert [syntax.id for syntax in core.syntaxes] == ["mdty"]
    assert set(core.converters) == {"mdty"}
    assert not core.themes and not core.icons and not core.emojis and not core.layouts
    assert not core.blocks


def test_syntaxes_are_declared_with_mime_and_extensions():
    registry = default_registry()
    md = registry.syntax("md")
    assert md is not None
    assert md.mime == "text/markdown"
    assert md.extensions == (".md", ".markdown")
    assert registry.syntax_provider("md") == "mdty.markdown"
    assert {s.id for s in registry.syntaxes()} >= {
        "mdty",
        "md",
        "html",
        "csv",
        "json",
        "txt",
        "pdf",
        "docx",
        "xlsx",
    }


def test_diagram_image_and_binary_syntaxes_are_declared():
    registry = default_registry()
    mermaid = registry.syntax("mermaid")
    png = registry.syntax("png")
    assert mermaid is not None and mermaid.kind is SyntaxKind.CODE
    assert png is not None and png.mime == "image/png" and png.kind is SyntaxKind.IMAGE
    assert registry.syntax(".png").id == "png"
    assert registry.syntax("application/octet-stream").id == "bin"
    assert registry.syntax_provider("mermaid") == "mdty.docs"


def test_reserved_ids_are_rejected():
    registry = PluginRegistry()
    with pytest.raises(ValueError, match="reserved by the grammar"):
        registry.register(
            SimplePlugin(PluginInfo("acme.a", "A"), syntaxes=(Syntax("embed", "text/x-embed"),))
        )
    with pytest.raises(ValueError, match="reserved by the grammar"):
        registry.register(SimplePlugin(PluginInfo("acme.b", "B"), blocks=(BlockType("embed", "Embed"),)))


def test_blocks_and_syntaxes_share_one_fence_namespace():
    registry = PluginRegistry()
    registry.register(
        SimplePlugin(PluginInfo("acme.a", "A"), syntaxes=(Syntax("mermaid", "text/x-mermaid"),))
    )
    registry.register(SimplePlugin(PluginInfo("acme.b", "B"), blocks=(BlockType("mermaid", "Mermaid"),)))
    assert any("one namespace" in problem for problem in registry.problems())


def test_syntax_resolves_by_id_extension_and_mime():
    registry = default_registry()
    assert registry.syntax("text/markdown").id == "md"
    assert registry.syntax(".md").id == "md"
    assert registry.syntax(".MD").id == "md"
    assert registry.syntax("application/pdf").id == "pdf"
    assert registry.syntax("nope") is None


def test_resolve_target_accepts_extension_and_mime():
    registry = default_registry()
    assert registry.resolve_target("html") == "html"
    assert registry.resolve_target(".html") == "html"
    assert registry.resolve_target("text/html") == "html"


def test_declared_syntax_without_converter_explains_itself():
    registry = default_registry()
    with pytest.raises(MdtyConversionError, match="declared, but no installed plugin converts to it"):
        registry.resolve_target("txt")  # declared by mdty.docs, nobody converts to it


def test_blocks_are_declared_with_properties_and_renderers():
    registry = default_registry()
    timeline = registry.block("timeline")
    assert timeline is not None
    assert [p.name for p in timeline.properties] == ["x", "marker", "lanes"]
    assert timeline.property("x").required
    assert set(timeline.renderers) == {"html"}
    assert registry.block_provider("timeline") == "mdty.web"
    assert registry.block("nope") is None


def test_render_block_dispatches_to_the_block_renderer(timeline):
    registry = default_registry()
    ds = timeline.datasets[0]
    rendered = registry.render_block(ds.blocks[0], ds, "html", ConvertOptions())
    assert rendered is not None
    assert "<svg" in rendered
    assert registry.render_block(ds.blocks[0], ds, "md", ConvertOptions()) is None


def test_plugin_concepts_are_indexed_with_provider():
    registry = default_registry()
    assert registry.taxonomy.provider("ui.check") == "mdty.web"
    assert registry.taxonomy.provider("core.annotation") == "mdty.core"


def test_unknown_target_lists_alternatives(contacts):
    with pytest.raises(MdtyConversionError, match="unknown target or syntax"):
        default_registry().convert(contacts, "nonsense")


def test_json_converter_round_trips_annotations(timeline):
    text = default_registry().convert(timeline, "json")
    assert '"concept": "ui.table"' in text
    assert '"concept": "ui.check"' in text
    assert '"group": "year"' in text


def test_csv_converter(contacts):
    text = default_registry().convert(contacts, "csv")
    assert text.splitlines()[0] == "id,name,email,active,tags"


def test_markdown_converter_strips_types_and_renders_checks(timeline):
    text = default_registry().convert(timeline, "md")
    assert "| year | arch | Change | Detail | SIMD | SHA-256 |" in text
    assert "enum(x86" not in text
    assert "\u2713" in text


def test_markdown_keep_types_writes_the_typed_header_row(timeline):
    """``--keep-types`` (SPEC §6.1): the schema travels with the prose instead of being stripped."""
    text = default_registry().convert(timeline, "md", options=ConvertOptions(keep_types=True))
    assert "| year: int [2011..2015] |" in text
    assert 'title: str "Change"' in text
    # The @ui.check columns lose their glyphs: a table that keeps its types must keep parseable cells.
    assert "\u2713" not in text
    assert "| true |" in text or "| true | " in text


def test_markdown_keep_types_output_re_parses_as_the_same_datasets(timeline):
    """The round trip §6.3 promises: types, labels, annotations and rows survive `mdty → md → mdty`."""
    text = default_registry().convert(timeline, "md", options=ConvertOptions(keep_types=True))
    restored = parse(text)
    assert (
        restored.metadata is not None and restored.metadata.extra["title"] == timeline.metadata.extra["title"]
    )
    assert [ds.name for ds in restored.datasets] == [ds.name for ds in timeline.datasets]
    for original, back in zip(timeline.datasets, restored.datasets, strict=True):
        assert back.description == original.description
        assert [write_column(col) for col in back.columns] == [write_column(col) for col in original.columns]
        assert back.rows == original.rows


def test_markdown_without_keep_types_is_still_the_renderer_hand_off(timeline):
    """The default is unchanged: labels, glyphs, no schema — one switch, two contracts."""
    text = default_registry().convert(timeline, "md")
    assert "| year | arch | Change |" in text
    assert "\u2713" in text
    assert "year: int" not in text


def test_html_converter_implements_the_ui_concepts(timeline):
    html = default_registry().convert(timeline, "html")
    assert "<!doctype html>" in html
    assert "<svg" in html  # @ui.timeline
    assert 'class="badge"' in html  # @ui.badge
    assert "<details>" in html  # @ui.details
    assert 'class="marker"' in html  # ui.timeline.marker
    assert "x86 \u00b7 Arm" in html  # rollup=union cell
    assert 'class="quiet"' in html  # quiet years, filled from the [2011..2015] range
    assert 'class="swatch"' in html  # @ui.legend + @css.color


def test_html_title_option(timeline):
    html = default_registry().convert(timeline, "html", options=ConvertOptions(title="Custom & Co"))
    assert "<title>Custom &amp; Co</title>" in html


def test_html_fragment_option(timeline):
    html = default_registry().convert(timeline, "html", options=ConvertOptions(standalone=False))
    assert "<!doctype html>" not in html
    assert "<table" in html


def test_register_rejects_duplicate_plugin_id():
    registry = PluginRegistry()
    registry.register(SimplePlugin(PluginInfo("mdty.core", "Core")))
    with pytest.raises(ValueError, match="duplicate plugin id"):
        registry.register(SimplePlugin(PluginInfo("mdty.core", "Core again")))


def test_register_rejects_duplicate_target():
    registry = PluginRegistry()
    registry.register(SimplePlugin(PluginInfo("one", "One"), converters={"html": lambda d, o: ""}))
    with pytest.raises(ValueError, match="already provided by 'one'"):
        registry.register(SimplePlugin(PluginInfo("two", "Two"), converters={"html": lambda d, o: ""}))


def test_register_rejects_invalid_ids():
    registry = PluginRegistry()
    with pytest.raises(ValueError, match="invalid plugin id"):
        registry.register(SimplePlugin(PluginInfo("Bad Id", "Bad")))
    with pytest.raises(ValueError, match="invalid converter target"):
        registry.register(SimplePlugin(PluginInfo("ok", "Ok"), converters={"HTML!": lambda d, o: ""}))
    with pytest.raises(ValueError, match="invalid syntax id"):
        registry.register(SimplePlugin(PluginInfo("ok2", "Ok"), syntaxes=(Syntax("Bad Id", "text/x"),)))
    with pytest.raises(ValueError, match="already claimed by syntax"):
        registry.register(
            SimplePlugin(
                PluginInfo("ok3", "Ok"),
                syntaxes=(
                    Syntax("aaa", "text/x-a", extensions=(".zz",)),
                    Syntax("bbb", "text/x-b", extensions=(".zz",)),
                ),
            )
        )


def test_plugin_concepts_must_be_unique_across_plugins():
    registry = PluginRegistry()
    concept = Concept("demo.thing", "Thing")
    registry.register(SimplePlugin(PluginInfo("demo", "Demo"), concepts=(concept,)))
    with pytest.raises(ValueError, match="duplicate concept id"):
        registry.register(SimplePlugin(PluginInfo("demo2", "Demo 2"), concepts=(concept,)))


def test_third_party_plugin_concepts_join_the_taxonomy():
    registry = PluginRegistry()
    registry.register(
        SimplePlugin(
            PluginInfo("acme.crypto", "Crypto pack"),
            concepts=(Concept("crypto.isa", "Instruction set", parents=("core.extension",)),),
            converters={"crypto": lambda d, o: "ok"},
        )
    )
    assert registry.taxonomy.get("crypto.isa") is not None
    assert registry.taxonomy.provider("crypto.isa") == "acme.crypto"
    assert registry.convert(parse_file(FIXTURES / "contacts.mdty"), "crypto") == "ok"


@pytest.mark.integration  # imports every package the workspace publishes (~0.8 G instructions): not a unit
def test_load_entry_points_registers_what_the_workspace_publishes():
    """The group is the only way a package brings targets of its own (docsparse's pdf/docx/xlsx, the backoffice's
    design kinds) — and which packages are installed is the *workspace's* business, never this library's.

    So the assertions are on the contract, against the registry a host really gets (the standard packs, then every
    publisher the workspace has installed): every loaded id registered a plugin, none is a duplicate and none repeats
    a standard pack, the standard packs keep their own targets, every other target belongs to a loaded publisher,
    and the whole registry is consistent (``problems() == []``). A plugin id may live in any namespace (``mdty.`` is
    the format's own packs, not a rule for a publisher).
    """
    registry = PluginRegistry()
    for plugin in STD_PLUGINS:
        registry.register(plugin)
    loaded = registry.load_entry_points()

    assert loaded == list(dict.fromkeys(loaded))  # ids, no duplicates
    ids = [plugin.info.id for plugin in registry.plugins()]
    std_ids = [plugin.info.id for plugin in STD_PLUGINS]
    assert ids == std_ids + loaded  # a publisher never repeats or displaces a standard pack
    assert {target: owner for target, owner in registry.targets().items() if owner in std_ids} == STD_TARGETS
    foreign = {target: owner for target, owner in registry.targets().items() if owner not in std_ids}
    assert set(foreign.values()) <= set(loaded), foreign  # every other target belongs to a loaded publisher
    assert registry.problems() == []


def test_load_entry_points_skips_a_broken_publisher(monkeypatch: pytest.MonkeyPatch):
    class Explodes:
        name = "broken"

        def load(self) -> object:
            raise ImportError("no such module")

    class NotAPlugin:
        name = "nonsense"

        def load(self) -> object:
            return object()

    monkeypatch.setattr(
        "bdutils_mdtyparse.plugins.registry.entry_points", lambda group: (Explodes(), NotAPlugin())
    )
    assert PluginRegistry().load_entry_points() == []  # one bad publisher never takes the registry down


def test_third_party_block_composes_with_a_converter():
    """A block plugin and a converter plugin that never heard of each other."""
    registry = PluginRegistry()
    registry.register(
        SimplePlugin(
            PluginInfo("acme.widgets", "Widgets"),
            blocks=(
                BlockType(
                    "callout",
                    "Callout",
                    properties=(Param("title", ParamKind.STR, "Heading", required=True),),
                    renderers={
                        "html": lambda block, ds, options: (
                            f"<aside>{block.properties.get('title', '')}</aside>"
                        )
                    },
                ),
            ),
        )
    )

    def to_html(document, options):
        return "".join(
            options.render_block(block, ds, "html") or "" for ds in document.datasets for block in ds.blocks
        )

    registry.register(
        SimplePlugin(
            PluginInfo("acme.html", "Html"),
            syntaxes=(Syntax("html", "text/html"),),
            converters={"html": to_html},
        )
    )
    assert registry.problems() == []
    doc = parse_file(FIXTURES / "contacts.mdty")
    doc.datasets[0].blocks.append(Block(type="callout", properties={"title": "Careful"}))
    assert registry.convert(doc, "html") == "<aside>Careful</aside>"


def test_problems_report_a_block_renderer_without_a_target():
    registry = PluginRegistry()
    registry.register(
        SimplePlugin(
            PluginInfo("acme.widgets", "Widgets"),
            blocks=(BlockType("callout", "Callout", renderers={"docx": lambda b, d, o: ""}),),
        )
    )
    assert any("not a converter target" in problem for problem in registry.problems())


def test_problems_report_a_converter_without_a_syntax():
    registry = PluginRegistry()
    registry.register(
        SimplePlugin(PluginInfo("acme.out", "Out"), converters={"docx": lambda d, o: ""}),
    )
    assert any("does not write a declared syntax" in problem for problem in registry.problems())


def test_the_md_target_keeps_rich_text_markers():
    """§3.5: a `str` cell carries native Markdown, and the Markdown target hands it on unchanged."""
    doc = parse("> format: mdty\n\n# S\n\n| a: str |\n|---|\n| *em* and **b** |\n")
    md = default_registry().convert(doc, "md", options=ConvertOptions())
    assert "| *em* and **b** |" in md
    html = default_registry().convert(doc, "html", options=ConvertOptions())
    assert "<em>em</em>" in html and "<strong>b</strong>" in html


def test_the_md_hand_off_carries_the_section_heading_and_its_prose():
    """The presentation hand-off is a *document*: the section title, its lead-in and its prose come along (§9.2)."""
    doc = parse(
        "> format: mdty\n> version: 1.1\n\n# Notes\n\nIntro.\n\n- a point\n\n| a: int |\n|---|\n| 1 |\n\nClosing.\n"
    )

    text = default_registry().convert(doc, "md", options=ConvertOptions())

    assert text.startswith("# Notes")
    assert "- a point" in text  # the description stays a list
    assert (
        text.index("Intro.") < text.index("| a |") < text.index("Closing.")
    )  # document order around the table
