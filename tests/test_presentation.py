"""Tests for the presentation layer — themes, icons, emoji, cards, panes, htmx, reveal (§10.7-10.9)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from bdutils_mdtyparse import parse, validate
from bdutils_mdtyparse.language.models import to_jsonable
from bdutils_mdtyparse.language.writer import write_document
from bdutils_mdtyparse.plugins import ConvertOptions, PluginRegistry, default_registry
from bdutils_mdtyparse.plugins.base import PluginInfo, SimplePlugin
from bdutils_mdtyparse.plugins.std.html_render import CSS_BASELINE, HTMX_CDN
from bdutils_mdtyparse.plugins.std.reveal import REVEAL_CDN
from bdutils_mdtyparse.plugins.std.theme import CONTRAST_THEME, DEFAULT_THEME
from bdutils_mdtyparse.protocol import Support
from bdutils_mdtyparse.vocabulary.resources import (
    COLOR_TOKENS,
    ColorScheme,
    Emoji,
    Icon,
    SchemeKind,
    Theme,
    is_valid_glyph_name,
    parse_theme_ref,
)

FIXTURES = Path(__file__).parent / "fixtures"

CARDS_DOC = """\
# Team

| name: str | role: str | icon: str | site: str |
|-----------|-----------|-----------|------------|
| Ada       | compiler  | rocket    | https://example.com/ada |
| Grace     | runtime   | star      | |

```cards
title: name
body: role
icon: icon
href: site
columns: 2
```
"""

PANES_DOC = """\
# Notes

| topic: str | body: str | icon: str |
|------------|-----------|-----------|
| Intro      | Welcome   | bulb      |
| Details    | Numbers   | chart     |

```panes
title: topic
body: body
icon: icon
```
"""


def _html(text: str, **options: object) -> str:
    doc = parse(text)
    return default_registry().convert(doc, "html", options=ConvertOptions(**options))  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Theme resources
# ---------------------------------------------------------------------------


def test_the_default_theme_defines_every_colour_token():
    assert DEFAULT_THEME.id == "default"
    assert DEFAULT_THEME.light.missing() == ()
    assert DEFAULT_THEME.dark is not None
    assert DEFAULT_THEME.dark.missing() == ()
    assert CONTRAST_THEME.light.missing() == ()


def test_every_declared_theme_covers_every_token_in_every_scheme():
    """No theme may leave a hole: a missing token is an undefined variable."""
    for theme in default_registry().resources().themes.values():
        for scheme in (theme.light, theme.dark):
            if scheme is None:
                continue
            assert set(scheme.tokens) == set(COLOR_TOKENS), f"{theme.id}/{scheme.kind}"


def test_a_single_scheme_theme_falls_back_to_light():
    theme = Theme(id="flat", title="Flat", light=DEFAULT_THEME.light)
    assert theme.scheme(SchemeKind.DARK) is theme.light
    assert theme.scheme("light") is theme.light


def test_registry_indexes_themes_icons_and_emoji():
    registry = default_registry()
    assert {t.id for t in registry.themes()} == {"default", "contrast"}
    assert registry.theme_provider("default") == "mdty.theme"
    assert registry.icon("check") is not None
    assert registry.emoji(":rocket:") is not None
    assert registry.emoji("+1").name == "thumbsup"  # alias
    assert registry.icon("acme:check") is None  # qualified lookup needs the provider


def test_a_second_provider_may_not_take_a_theme_id():
    registry = PluginRegistry()
    registry.register(
        SimplePlugin(
            info=PluginInfo(id="acme.themes", title="Acme", support=Support("1.0")),
            themes=(DEFAULT_THEME,),
        )
    )
    with pytest.raises(ValueError, match="already provided"):
        registry.register(
            SimplePlugin(
                info=PluginInfo(id="acme.more", title="Acme more", support=Support("1.0")),
                themes=(DEFAULT_THEME,),
            )
        )


def test_malformed_glyph_declarations_are_refused():
    registry = PluginRegistry()
    with pytest.raises(ValueError, match="invalid icon name"):
        registry.register(
            SimplePlugin(
                info=PluginInfo(id="acme.bad", title="Bad", support=Support("1.0")),
                icons=(Icon(name="Not An Icon", svg="<path/>"),),
            )
        )
    with pytest.raises(ValueError, match="has no character"):
        registry.register(
            SimplePlugin(
                info=PluginInfo(id="acme.empty", title="Empty", support=Support("1.0")),
                emojis=(Emoji(name="ghost", char=""),),
            )
        )
    assert is_valid_glyph_name("+1") and is_valid_glyph_name("-1") and not is_valid_glyph_name(":x:")


def test_an_incomplete_theme_is_a_registry_problem():
    registry = PluginRegistry()
    registry.register(
        SimplePlugin(
            info=PluginInfo(id="acme.skin", title="Skin", support=Support("1.0")),
            themes=(
                DEFAULT_THEME,
                Theme(
                    id="partial",
                    title="Partial",
                    light=ColorScheme(SchemeKind.LIGHT, {"bg": "#fff"}),
                ),
            ),
        )
    )
    problems = registry.problems()
    assert any("partial" in problem and "missing colour tokens" in problem for problem in problems)


# ---------------------------------------------------------------------------
# Metadata: theme and scheme
# ---------------------------------------------------------------------------


def test_metadata_theme_and_scheme_round_trip():
    text = "> format: mdty\n> version: 1.0\n> theme: contrast\n> scheme: dark\n\n# T\n\n| a: int |\n|---|\n| 1 |\n"
    doc = parse(text)
    metadata = doc.datasets[0].metadata
    assert metadata is not None
    assert (metadata.theme, metadata.scheme) == ("contrast", "dark")
    assert validate(doc) == []
    written = write_document(doc)
    assert "> theme: contrast" in written and "> scheme: dark" in written
    assert to_jsonable(parse(written)) == to_jsonable(doc)


def test_unknown_theme_and_scheme_are_warnings():
    doc = parse(
        "> format: mdty\n> version: 1.0\n> theme: nope\n> scheme: sepia\n\n# T\n\n| a: int |\n|---|\n| 1 |\n"
    )
    messages = [issue.message for issue in validate(doc)]
    assert any("unknown theme 'nope'" in message for message in messages)
    assert any("unknown scheme 'sepia'" in message for message in messages)
    assert all(issue.severity == "warning" for issue in validate(doc))


# ---------------------------------------------------------------------------
# Icons & emoji in documents
# ---------------------------------------------------------------------------


def test_glyph_columns_render_icons_and_emoji():
    text = "# T\n\n| ok: bool @ui.check(glyph=check) | icon: str @ui.icon | mood: str @ui.emoji |\n|---|---|---|\n| true | check | rocket |\n"
    html = _html(text)
    assert 'class="mdty-icon"' in html  # the check glyph comes from the icon provider
    assert 'class="mdty-emoji"' in html and "🚀" in html


def test_a_fixed_name_glyph_column_renders_one_glyph():
    html = _html("# T\n\n| a: str @ui.icon(name=star) |\n|---|\n| anything |\n")
    assert html.count('class="mdty-icon"') == 1
    assert 'aria-label="Star"' in html


def test_unknown_glyphs_degrade_to_their_name():
    html = _html("# T\n\n| a: str @ui.icon |\n|---|\n| nope |\n")
    assert "glyph-missing" in html and "nope" in html
    doc = parse("# T\n\n| a: str @ui.icon |\n|---|\n| nope |\n")
    issues = validate(doc)
    assert any("not provided by any plugin" in issue.message for issue in issues)


def test_css_color_can_reference_a_theme_token():
    text = (
        "> format: mdty\n> version: 1.0\n\n# T\n\n"
        "| arch: enum(x86\\|arm) @css.color(value=x86, token=positive) |\n|---|\n| x86 |\n"
    )
    doc = parse(text)
    assert validate(doc) == []
    assert "var(--mdty-positive)" in _html(text)


def test_css_color_on_a_value_colours_the_text():
    html = _html(
        "# S\n\n"
        "| state: enum(ok\\|down) @css.color(value=ok, token=positive) "
        "@css.color(value=down, token=danger) | note: str |\n|---|----|\n| ok | fine |\n| down | broken |\n"
    )
    assert '<span class="tone" style="color:var(--mdty-positive)">ok</span>' in html
    assert '<span class="tone" style="color:var(--mdty-danger)">down</span>' in html


def test_css_color_without_a_value_swatches_each_token_it_names():
    """The self-naming form: a token reference table shows its own palette."""
    html = _html(
        "# Tokens\n\n| token: str @css.color | note: str |\n|---|----|\n"
        "| accent | brand |\n| accent-text | on accent |\n| nope | not a token |\n"
    )
    assert '<i class="swatch" style="background:var(--mdty-accent)"></i>accent' in html
    assert "var(--mdty-accent-text)" in html
    assert "nope</span>" not in html  # unknown token: plain text, not a swatch
    doc = parse("> format: mdty\n> version: 1.0\n\n# Tokens\n\n| token: str @css.color |\n|---|\n| nope |\n")
    assert any("is not a theme colour token" in i.message for i in validate(doc))


def test_the_page_pins_the_css_baseline_and_a_colour_scheme():
    html = _html("# T\n\n| a: int |\n|---|\n| 1 |\n")
    assert CSS_BASELINE in html
    assert '<meta name="color-scheme" content="light dark">' in html
    dark = _html("# T\n\n| a: int |\n|---|\n| 1 |\n", scheme="dark")
    assert '<meta name="color-scheme" content="dark">' in dark


# ---------------------------------------------------------------------------
# Theme CSS
# ---------------------------------------------------------------------------


def test_html_carries_the_theme_tokens_and_dark_override():
    html = _html("# T\n\n| a: int |\n|---|\n| 1 |\n")
    assert "--mdty-accent:" in html
    assert "prefers-color-scheme: dark" in html  # auto scheme: light + dark override
    assert "var(--mdty-text)" in html


def test_scheme_can_be_forced_and_the_theme_chosen():
    dark = _html("# T\n\n| a: int |\n|---|\n| 1 |\n", scheme="dark")
    assert "color-scheme:dark" in dark
    contrast = _html("# T\n\n| a: int |\n|---|\n| 1 |\n", theme="contrast")
    assert CONTRAST_THEME.light.tokens["accent"] in contrast
    assert DEFAULT_THEME.light.tokens["accent"] not in contrast


def test_the_document_metadata_selects_the_theme():
    html = _html("> theme: contrast\n\n# T\n\n| a: int |\n|---|\n| 1 |\n")
    assert CONTRAST_THEME.light.tokens["accent"] in html


# ---------------------------------------------------------------------------
# htmx
# ---------------------------------------------------------------------------


def test_html_is_htmx_native_by_default():
    html = _html("# T\n\n| a: int |\n|---|\n| 1 |\n")
    assert "htmx.min.js" in html
    assert 'hx-boost="true"' in html


def test_htmx_can_be_turned_off():
    html = _html("# T\n\n| a: int |\n|---|\n| 1 |\n", htmx=False)
    assert "htmx" not in html
    assert "hx-boost" not in html


def test_a_standalone_page_fetches_only_the_runtime():
    html = _html("# T\n\n| a: int |\n|---|\n| 1 |\n")
    remote = re.findall(r'(?:src|href)="(https?://[^"]+)"', html)
    assert remote == [HTMX_CDN]
    assert 'integrity="sha384-' in html and 'crossorigin="anonymous"' in html
    assert 'rel="icon"' in html and "data:image/svg+xml" in html


def test_a_deck_fetches_only_integrity_pinned_assets():
    deck = default_registry().convert(parse(PANES_DOC), "reveal")
    remote = re.findall(r'(?:src|href)="(https?://[^"]+)"', deck)
    assert remote == [f"{REVEAL_CDN}/dist/reveal.css", f"{REVEAL_CDN}/dist/reveal.js"]
    assert deck.count('integrity="sha384-') == len(remote)
    assert 'rel="icon"' in deck


def test_a_fragment_omits_the_page_shell():
    fragment = _html("# T\n\n| a: int |\n|---|\n| 1 |\n", standalone=False)
    assert not fragment.startswith("<!doctype")


# ---------------------------------------------------------------------------
# Cards & panes
# ---------------------------------------------------------------------------


def test_cards_render_one_card_per_row():
    html = _html(CARDS_DOC)
    assert html.count('class="mdty-cards"') == 1
    assert "--mdty-cols:2" in html  # `columns: 2`
    assert '<a class="card" href="https://example.com/ada">' in html  # the linked row
    assert '<article class="card">' in html  # the plain one
    assert "mdty-icon" in html  # icon column resolved a provider glyph
    assert "mdty-emoji" in html  # the star row is an emoji


def test_panes_render_exclusive_details():
    html = _html(PANES_DOC)
    assert 'class="mdty-panes"' in html
    assert html.count("<details") == 2
    assert 'name="panes-notes"' in html and " open" in html
    assert 'class="pane-icon"' in html


def test_panes_with_src_wire_htmx_and_degrade_without_it():
    text = (
        "# T\n\n| tab: str | src: str |\n|---|---|\n| One | /frag/one |\n"
        "\n```panes\ntitle: tab\nsrc: src\n```\n"
    )
    html = _html(text)
    assert 'hx-get="/frag/one"' in html
    assert 'hx-trigger="toggle once"' in html
    assert 'hx-swap="innerHTML"' in html
    assert "loads when this pane opens" in html
    plain = _html(text, htmx=False)
    assert "hx-get" not in plain
    assert "htmx disabled" in plain


# ---------------------------------------------------------------------------
# Reveal
# ---------------------------------------------------------------------------


def test_reveal_renders_datasets_as_overview_slides():
    deck = default_registry().convert(parse(PANES_DOC), "reveal")
    assert 'class="reveal"' in deck and 'class="slides"' in deck
    assert "reveal.js" in deck
    assert "<h2>Notes</h2>" in deck
    assert "mdty-panes" not in deck  # panes are a page component, not a slide


def test_reveal_renders_slides_blocks_row_by_row():
    text = (
        "# Deck\n\n| title: str | body: str | notes: str |\n|---|---|---|\n"
        "| Hello | World | say hi |\n| Second | Again | |\n"
        "\n```slides\ntitle: title\nbody: body\nnotes: notes\n```\n"
    )
    deck = default_registry().convert(parse(text), "reveal")
    assert deck.count("<section>") == 2  # one slide per row
    assert "<h2>Hello</h2>" in deck and "<h2>Second</h2>" in deck
    assert '<aside class="notes">say hi</aside>' in deck


def test_reveal_uses_the_theme_tokens():
    deck = default_registry().convert(
        parse("> theme: contrast\n\n# T\n\n| a: int |\n|---|\n| 1 |\n"), "reveal"
    )
    assert "--r-background-color:" in deck
    assert CONTRAST_THEME.light.tokens["bg"] in deck


def test_reveal_resolves_by_extension_and_mime():
    registry = default_registry()
    assert registry.resolve_target(".reveal.html") == "reveal"
    assert registry.resolve_target("application/x-mdty-reveal") == "reveal"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_resource_listings(mdty_cli):
    assert "contrast" in mdty_cli(["themes", "list"]).stdout
    assert "accent" in mdty_cli(["themes", "show", "default"]).stdout
    assert "check" in mdty_cli(["icons", "list", "--search", "check"]).stdout
    assert "rocket" in mdty_cli(["emojis", "list", "--search", "rocket"]).stdout
    assert "unknown theme" in mdty_cli(["themes", "show", "nope"]).stdout


def test_cli_convert_accepts_presentation_flags(mdty_cli):
    result = mdty_cli(
        [
            "convert",
            str(FIXTURES / "timeline.mdty"),
            "--to",
            "html",
            "--theme",
            "contrast",
            "--scheme",
            "dark",
            "--no-htmx",
        ],
    )
    assert result.exit_code == 0
    assert "color-scheme:dark" in result.stdout
    assert "htmx" not in result.stdout


def test_cli_convert_to_reveal(tmp_path, mdty_cli):
    out = tmp_path / "deck.reveal.html"
    result = mdty_cli(["convert", str(FIXTURES / "timeline.mdty"), "--to", "reveal", "--out", str(out)])
    assert result.exit_code == 0
    assert 'class="slides"' in out.read_text(encoding="utf-8")


def test_cli_version_reports_resources(mdty_cli):
    result = mdty_cli(["version"])
    assert "resources:" in result.stdout and "themes" in result.stdout


# ── a theme only the HOST provides (§10.7 `design:` references) ───────────────────────────────────────────────


def _host_theme(ref: str, accent: str) -> Theme:
    return Theme(
        id=ref,
        title="Host theme",
        light=ColorScheme(SchemeKind.LIGHT, {**DEFAULT_THEME.light.tokens, "accent": accent}),
    )


def test_a_plain_theme_id_is_not_a_reference():
    """``default`` and ``acme.solar`` are the registry's ids; only ``<scheme>:<name>[@<version>]`` is a host's."""
    assert parse_theme_ref("default") is None
    assert parse_theme_ref("acme.solar") is None
    assert parse_theme_ref("design") is None

    reference = parse_theme_ref("design:acme-solar@1.2.0")

    assert reference is not None
    assert (reference.scheme, reference.name, reference.version) == ("design", "acme-solar", "1.2.0")
    assert reference.text == "design:acme-solar@1.2.0"
    assert parse_theme_ref("design:acme").version is None


def test_a_host_resolves_the_theme_a_document_references() -> None:
    doc = parse("> format: mdty\n> version: 1.0\n> theme: design:acme@1\n\n# T\n| a: str |\n|---|\n| x |\n")
    asked: list[str] = []

    def resolver(reference):
        asked.append(reference.text)
        return _host_theme(reference.text, "#123456") if reference.scheme == "design" else None

    rendered = default_registry().convert(doc, "html", options=ConvertOptions(theme_resolver=resolver))

    assert asked == ["design:acme@1"]
    assert "#123456" in rendered
    assert DEFAULT_THEME.light.tokens["accent"] not in rendered


def test_a_reference_nobody_resolves_falls_back_to_the_default_and_validates_as_unknown() -> None:
    text = "> format: mdty\n> version: 1.0\n> theme: design:acme@1\n\n# T\n| a: str |\n|---|\n| x |\n"
    doc = parse(text)

    rendered = default_registry().convert(doc, "html")

    assert DEFAULT_THEME.light.tokens["accent"] in rendered
    assert "design:acme@1" not in rendered
    found = [i for i in validate(doc) if i.code == "mdty.meta.theme"]
    assert len(found) == 1 and "design:acme@1" in found[0].message


def test_the_resolver_is_never_asked_for_a_registry_theme() -> None:
    doc = parse("> format: mdty\n> version: 1.0\n> theme: contrast\n\n# T\n| a: str |\n|---|\n| x |\n")
    asked: list[str] = []

    rendered = default_registry().convert(
        doc, "html", options=ConvertOptions(theme_resolver=lambda ref: asked.append(ref.text))
    )

    assert asked == [] and CONTRAST_THEME.light.tokens["accent"] in rendered
