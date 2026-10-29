"""``@ui.avatar``: providers, the chain, entity kinds, rendering and the offline guarantees (§10.7)."""

from __future__ import annotations

import re
from functools import cache
from urllib.parse import unquote

import pytest

from bdutils_mdtyparse import parse, validate
from bdutils_mdtyparse.plugins import ConvertOptions
from bdutils_mdtyparse.plugins.base import PluginInfo, SimplePlugin
from bdutils_mdtyparse.plugins.registry import PluginRegistry
from bdutils_mdtyparse.plugins.std import STD_PLUGINS
from bdutils_mdtyparse.plugins.std.avatars import host_of, initials_of, initials_svg
from bdutils_mdtyparse.vocabulary.resources import (
    DEFAULT_AVATAR_CHAIN,
    Avatar,
    AvatarKind,
    AvatarProvider,
    AvatarRequest,
)

HASH = "205e460b479e2e5b48aec07710c08d50"


@cache
def _registry() -> PluginRegistry:
    """The standard plugins only — never the process-global registry, which a host (or a batched suite sharing
    this process) may have added providers to, and which entry points can extend."""
    registry = PluginRegistry()
    for plugin in STD_PLUGINS:
        registry.register(plugin)
    return registry


def _resources():
    return _registry().resources()


def _providers_of(request: AvatarRequest, chain=None) -> list[str]:
    return [a.provider for a in _resources().avatars(request, chain)]


def test_the_default_chain_walks_row_image_gravatar_favicon_dicebear_initials() -> None:
    full = AvatarRequest(
        name="Ada Quill",
        kind="contact",
        src="https://example.org/a.png",
        gravatar_hash=HASH,
        domain="openssl.org",
    )
    # logodev is a host plugin: absent here, so the chain simply skips it.
    assert _providers_of(full) == ["src", "gravatar", "favicon", "dicebear", "initials"]
    assert DEFAULT_AVATAR_CHAIN[0] == "src" and DEFAULT_AVATAR_CHAIN[-1] == "initials"
    # A bare label still gets generated art and the offline mark.
    assert _providers_of(AvatarRequest(name="Cy Dunn", kind="contact")) == ["dicebear", "initials"]


def test_provider_urls_match_the_platform_builders() -> None:
    by = {
        a.provider: a
        for a in _resources().avatars(
            AvatarRequest(
                name="Ada Quill",
                kind="contact",
                gravatar_hash=HASH,
                domain="https://www.OpenSSL.org/about",
                size=32,
            )
        )
    }
    # Gravatar: precomputed hash only, 2x size, d=404 so a missing image falls through (not to Gravatar art).
    assert by["gravatar"].url == f"https://www.gravatar.com/avatar/{HASH}?s=64&d=404"
    # DiceBear: the portal's dicebearAvatar shape — kind collection, hyphen-sanitised seed.
    assert by["dicebear"].url == "https://api.dicebear.com/9.x/adventurer/svg?seed=Ada-Quill"
    # Favicon: the faviconV2 endpoint, host normalised (scheme, path and www dropped).
    assert by["favicon"].url.startswith("https://t1.gstatic.com/faviconV2?client=SOCIAL&type=FAVICON")
    assert "url=https%3A%2F%2Fopenssl.org" in by["favicon"].url
    assert all(by[p].network for p in ("gravatar", "dicebear", "favicon"))


def test_hosts_and_initials_are_normalised() -> None:
    assert host_of("https://www.Example.org/path?q=1") == "example.org"
    assert host_of("someone@Example.ORG") == "example.org"
    assert host_of("") == "" and host_of("   ") == ""
    assert [initials_of(n) for n in ("Ada Quill", "ada", "  ", "Jo-Ann Smith-Lee", "@@")] == [
        "AQ",
        "AD",
        "?",
        "JS",
        "?",
    ]
    # Deterministic: the same seed is the same colour; a different seed differs; shape sets the corner radius.
    assert initials_svg("Ada", "s1") == initials_svg("Ada", "s1")
    assert initials_svg("Ada", "s1") != initials_svg("Ada", "s2")
    assert 'rx="32"' in initials_svg("Ada", "s") and 'rx="12"' in initials_svg("Ada", "s", shape="rounded")


def test_only_safe_explicit_images_are_accepted() -> None:
    safe = ["https://example.org/a.png", "data:image/png;base64,AAAA", "data:image/svg+xml;utf8,%3Csvg%3E"]
    unsafe = [
        "javascript:alert(1)",
        "http://example.org/a.png",
        "data:text/html;base64,AAAA",
        "file:///etc/passwd",
        "",
    ]
    assert [bool(_resources().avatars(AvatarRequest(name="x", src=s), ["src"])) for s in safe] == [True] * 3
    assert [bool(_resources().avatars(AvatarRequest(name="x", src=s), ["src"])) for s in unsafe] == [
        False
    ] * 5


def test_offline_requests_get_only_self_contained_avatars() -> None:
    req = AvatarRequest(
        name="Ada Quill",
        kind="contact",
        src="https://example.org/a.png",
        gravatar_hash=HASH,
        domain="openssl.org",
        offline=True,
    )
    avatars = _resources().avatars(req)
    assert [a.provider for a in avatars] == ["initials"] and not any(a.network for a in avatars)
    inline = AvatarRequest(name="x", src="data:image/png;base64,AAAA", offline=True)
    assert [a.provider for a in _resources().avatars(inline)] == ["src", "initials"]
    assert "AQ" in unquote(avatars[0].url)


def test_unknown_providers_and_kinds_degrade_instead_of_failing() -> None:
    req = AvatarRequest(name="Thing", kind="no-such-kind", gravatar_hash="not-hex")
    assert _providers_of(req, ["logodev", "gravatar", "dicebear"]) == [
        "dicebear"
    ]  # unknown + declined are skipped
    assert "api.dicebear.com/9.x/initials/" in _resources().avatars(req, ["dicebear"])[0].url


def test_a_host_plugin_adds_a_provider_and_a_kind_through_the_plugin_api() -> None:
    def logodev(request: AvatarRequest, kind: AvatarKind | None) -> Avatar | None:
        return Avatar(f"https://img.logo.dev/{request.domain}", "logodev", True) if request.domain else None

    registry = PluginRegistry()
    for plugin in STD_PLUGINS:
        registry.register(plugin)
    registry.register(
        SimplePlugin(
            info=PluginInfo(id="host.avatars", title="Host avatars"),
            avatar_providers=(AvatarProvider("logodev", "Logo.dev", logodev, "Brand logos."),),
            avatar_kinds=(AvatarKind("tenant_org", "Tenant org", "shapes", "rounded"),),
        )
    )
    resources = registry.resources()
    req = AvatarRequest(name="OpenSSL", kind="tenant_org", domain="openssl.org")
    assert [a.provider for a in resources.avatars(req)] == ["logodev", "favicon", "dicebear", "initials"]
    assert "/shapes/" in resources.avatars(req, ["dicebear"])[0].url
    assert registry.avatar_provider_owner("logodev") == "host.avatars"
    # Ids are unique: a second provider under the same id is a registration error, not a silent shadow.
    with pytest.raises(ValueError, match="already provided"):
        registry.register(
            SimplePlugin(
                info=PluginInfo(id="host.avatars2", title="x"),
                avatar_providers=(AvatarProvider("logodev", "dup", logodev),),
            )
        )


_DOC = """\
> format: mdty
> version: 1.0
> title: People
> count: 1

# People

| name: str @ui.avatar(kind=contact, src=photo, hash=gravatar, size=32) | photo: str? | gravatar: str? |
|---|---|---|
| Ada Quill | | 205e460b479e2e5b48aec07710c08d50 |
| Bo <Marsh> | https://example.org/bo.png | |
| Cy Dunn | javascript:alert(1) | |
"""


def test_html_renders_each_row_with_a_nested_fallback_chain() -> None:
    doc = parse(_DOC)
    assert [i for i in validate(doc) if i.severity == "error"] == []
    html = _registry().convert(doc, "html")
    cells = re.findall(r'<span class="mdty-avatar-cell">.*?</span></span>', html, re.S)
    assert len(cells) == 3
    ada, bo, cy = cells
    assert 'data-avatar="gravatar"' in ada and '<object data="https://www.gravatar.com/avatar/' in ada
    assert ada.count("<object") == 2  # gravatar -> dicebear, then the offline initials
    assert 'data-avatar="src"' in bo and "background-image:url(https://example.org/bo.png)" in bo
    assert "Bo &lt;Marsh&gt;" in bo and 'aria-label="Bo &lt;Marsh&gt;"' in bo  # label escaped everywhere
    # The unsafe src is refused as an image (it is still the row's *text*), and the chain moves on.
    assert 'data="javascript:' not in html and 'src="javascript:' not in html
    assert 'data-avatar="dicebear"' in cy
    # Every cell ends on the offline initials <img> — the guaranteed last resort.
    assert all('<img src="data:image/svg+xml' in c for c in cells)
    assert "--mdty-avatar-size:32px" in ada


def test_untrusted_and_no_network_renders_make_no_third_party_request() -> None:
    doc = parse(_DOC)
    for options in (ConvertOptions(untrusted=True), ConvertOptions(avatar_network=False, htmx=False)):
        html = _registry().convert(doc, "html", options=options)
        assert "<object" not in html
        assert not re.search(r'(?:src|data)="https?://', html)
        assert html.count('<img src="data:image/svg+xml') == 3


def test_validation_flags_a_binding_to_a_missing_column() -> None:
    bad = _DOC.replace("src=photo", "src=nope")
    assert "mdty.annotation.column" in [i.code for i in validate(parse(bad))]


def test_cards_use_the_avatar_of_their_title_column() -> None:
    doc = parse(
        "> format: mdty\n> version: 1.0\n> title: T\n> count: 1\n\n# Who\n\n"
        "| name: str @ui.avatar(kind=contact) | role: str |\n|---|---|\n| Ada | chair |\n\n"
        "```cards\ntitle: name\nbody: role\n```\n"
    )
    html = _registry().convert(doc, "html")
    card = re.search(r'<article class="card">.*?</article>', html, re.S)
    assert card is not None and 'class="mdty-avatar-cell"' in card.group(0)


def test_a_hidden_column_stays_data_but_leaves_the_grid() -> None:
    source = (
        "> format: mdty\n> version: 1.0\n\n# People\n\n"
        "| name: str @ui.avatar(kind=contact, hash=digest) | digest: str? @ui.hidden | role: str |\n"
        "|---|---|---|\n| Ada Quill | 205e460b479e2e5b48aec07710c08d50 | chair |\n"
    )
    html = _registry().convert(parse(source), "html", options=ConvertOptions(htmx=False))
    assert "<th>digest</th>" not in html and "<th>role</th>" in html
    assert "gravatar.com/avatar/205e460b479e2e5b48aec07710c08d50" in html


def test_a_row_photo_is_never_an_object_and_cannot_break_out_of_its_style_attribute() -> None:
    """An <object> executes the document it loads (an SVG's script); a photo URL names any host."""
    evil = 'https://example.org/a.svg?x=\') ;}</style><script>alert(1)</script>\\"onload="x'
    doc = parse(_DOC.replace("https://example.org/bo.png", evil))
    html = _registry().convert(doc, "html")
    bo = re.search(
        r'<span class="mdty-avatar-cell">(?:(?!mdty-avatar-cell).)*?Bo &lt;Marsh&gt;.*?</span></span>',
        html,
        re.S,
    )
    assert bo is not None
    cell = bo.group(0)
    assert '<object data="https://example.org' not in cell and "<script" not in cell
    style = re.search(r'class="mdty-avatar-photo" style="([^"]*)"', cell)
    assert style is not None and style.group(1).count("url(") == 1
    assert not re.search(r"[\s'\"]", style.group(1).split("url(", 1)[1].rsplit(")", 1)[0])
