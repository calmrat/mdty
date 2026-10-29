"""Presentation resources — colour schemes, icons and emoji (§10.7).

The protocol keeps *data* and *presentation* apart: a document says what it
means (typed tables, annotations, blocks) and the renderer decides how it
looks.  This module is the vocabulary that decision is written in:

``Theme`` / ``ColorScheme``
    A named palette.  A theme carries up to two schemes — one ``light`` and
    one ``dark`` — each a mapping of the **colour tokens** below to CSS
    colour values.  Renderers emit the tokens as custom properties
    (``--mdty-accent`` …), so every rule can reference them and a document
    restyles by naming a different theme (``> theme: contrast``).
``Icon``
    A vector glyph, by name — the inner markup of an SVG (shapes, no
    wrapper), drawn in ``currentColor`` on a 24x24 grid.
``Emoji``
    A Unicode character, by shortcode (``rocket``, ``+1``), with aliases.

None of this is hardcoded: plugins *provide* resources (``mdty.theme`` ships
the built-in default palette, icon set and emoji table; a third-party plugin
adds more, or shadows a name with a qualified ``plugin-id:name`` lookup) and
:class:`~bdutils_mdtyparse.plugins.registry.PluginRegistry` indexes them.  A
document that uses a resource nobody provides still parses — it renders with
the fallback (unknown glyphs degrade to their name) and validation warns.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

#: The colour tokens a scheme is written in.  This is protocol vocabulary,
#: not plugin vocabulary: renderers map each token to a CSS custom property
#: (``--mdty-<token>``) and a theme supplies the values.  A theme MUST
#: define every one of them (``PluginRegistry.problems`` enforces it), so a
#: stylesheet never has to guess a fallback.
COLOR_TOKENS: tuple[str, ...] = (
    "bg",  # page background
    "panel",  # raised surface: table header, card, pane
    "text",  # primary text
    "muted",  # secondary text, captions, quiet rows
    "border",  # hairlines and separators
    "accent",  # brand/accent colour (markers, links, active tab)
    "accent-text",  # text on an accent fill
    "positive",  # success / present
    "warning",  # caution / partial
    "danger",  # error / absent
    "info",  # neutral emphasis
    "code",  # code and embed backgrounds
)

#: Values ``ConvertOptions.scheme`` / ``> scheme:`` accept.  ``auto`` follows
#: the reader's ``prefers-color-scheme``; the other two force a kind.
SCHEME_VALUES: tuple[str, ...] = ("auto", "light", "dark")

#: A theme id: lowercase dotted segments (``default``, ``acme.solar``).
_ID_RE = re.compile(r"^[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)*$")

#: A theme **reference**: ``<scheme>:<name>[@<version>]`` (``design:acme-solar@1.2.0``) — the id a document
#: writes when the palette lives outside the plugin registry, and only its host can supply it (§10.7).
_REF_RE = re.compile(r"^(?P<scheme>[a-z][a-z0-9-]*):(?P<name>[^\s@:]+)(?:@(?P<version>[^\s@]+))?$")

#: A glyph name: lowercase, digits, ``+``/``-``/``_`` (emoji shortcodes such
#: as ``+1`` and ``-1`` are real names, leading sign included).
_GLYPH_RE = re.compile(r"^[a-z0-9+-][a-z0-9+_-]*$")


class SchemeKind(StrEnum):
    """Which side of a colour scheme a palette is for."""

    LIGHT = "light"
    DARK = "dark"


@dataclass(frozen=True, slots=True)
class ColorScheme:
    """One palette: colour token → CSS colour value."""

    kind: SchemeKind
    tokens: Mapping[str, str]

    def token(self, name: str) -> str | None:
        """The value of *name*, or ``None`` when the palette omits it."""
        return self.tokens.get(name)

    def missing(self) -> tuple[str, ...]:
        """Tokens the palette does not define (``()`` when complete)."""
        return tuple(name for name in COLOR_TOKENS if name not in self.tokens)

    def to_jsonable(self) -> dict[str, object]:
        return {"kind": self.kind.value, "tokens": dict(self.tokens)}


@dataclass(frozen=True, slots=True)
class ThemeRef:
    """A theme reference: the palette is the *host's* to supply (§10.7).

    ``design:acme-solar@1.2.0`` names a theme of the host's own domain (an approved brand theme, a stored
    artefact) rather than one a plugin provides under a plain id. The host resolves it — ``ThemeResolver`` in
    :class:`~bdutils_mdtyparse.plugins.base.ConvertOptions` — and a reference nobody resolves falls back to the
    default theme, exactly like an unknown id (validation warns about both).
    """

    scheme: str
    name: str
    version: str | None = None
    text: str = ""
    """The reference as written (the key the resolved theme is indexed under)."""

    def to_jsonable(self) -> dict[str, object]:
        return {"scheme": self.scheme, "name": self.name, "version": self.version, "ref": self.text}


def parse_theme_ref(theme_id: str) -> ThemeRef | None:
    """The reference *theme_id* is, or ``None`` when it is a plain theme id (``default``, ``acme.solar``)."""
    text = theme_id.strip()
    if _REF_RE.match(text) is None:
        return None
    scheme, _, rest = text.partition(":")
    name, _, version = rest.partition("@")
    return ThemeRef(scheme=scheme, name=name, version=version or None, text=text)


@dataclass(frozen=True, slots=True)
class Theme:
    """A named palette with a light scheme and, optionally, a dark one.

    ``title``/``summary`` are for humans (``mdty themes list``); the renderer
    only reads the schemes.  ``dark is None`` means the theme has a single
    palette — a forced ``dark`` scheme then falls back to ``light``.
    """

    id: str
    title: str
    summary: str = ""
    light: ColorScheme = field(default_factory=lambda: ColorScheme(SchemeKind.LIGHT, {}))
    dark: ColorScheme | None = None

    def scheme(self, kind: SchemeKind | str) -> ColorScheme:
        """The palette for *kind*: the dark one when asked for and present, else light."""
        wanted = SchemeKind(kind)
        if wanted is SchemeKind.DARK and self.dark is not None:
            return self.dark
        return self.light

    def to_jsonable(self) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "summary": self.summary,
            "light": self.light.to_jsonable(),
            "dark": self.dark.to_jsonable() if self.dark is not None else None,
        }


@dataclass(frozen=True, slots=True)
class Layout:
    """A named layout: how wide a section is, and how its children arrange.

    ``css`` is the declaration block a renderer emits for the class it
    derives from ``id`` (``mdty-layout-<id>``) — a provider's contribution,
    the same trust level as an icon's markup.  The declaration is emitted
    once per document, so a layout may style its container and its direct
    children and nothing else.  ``columns`` (the number in
    ``@ui.layout(mode=grid, columns=3)``) is passed to the CSS as the custom
    property ``--mdty-cols``.
    """

    id: str
    title: str
    summary: str = ""
    css: str = ""

    def to_jsonable(self) -> dict[str, object]:
        return {"id": self.id, "title": self.title, "summary": self.summary, "css": self.css}


@dataclass(frozen=True, slots=True)
class Icon:
    """A named vector glyph: SVG inner markup, drawn on a 24x24 grid.

    ``svg`` is the *inside* of the ``<svg>`` element (paths and shapes), in
    ``currentColor`` — which is what makes an icon inheritable: a renderer
    wraps it once, with the right size and colour, everywhere it appears.
    """

    name: str
    svg: str
    title: str = ""

    def to_jsonable(self) -> dict[str, object]:
        return {"name": self.name, "title": self.title, "svg": self.svg}


@dataclass(frozen=True, slots=True)
class Emoji:
    """A named Unicode character, by shortcode, with optional aliases."""

    name: str
    char: str
    title: str = ""
    aliases: tuple[str, ...] = ()

    @property
    def names(self) -> tuple[str, ...]:
        """The name and every alias."""
        return (self.name, *self.aliases)

    def to_jsonable(self) -> dict[str, object]:
        return {"name": self.name, "char": self.char, "title": self.title, "aliases": list(self.aliases)}


@dataclass(frozen=True, slots=True)
class AvatarKind:
    """An entity *kind* and how its avatar looks when nothing better is known.

    ``collection`` is the DiceBear style the kind falls back on (the platform's
    ``EntityKindConfig.avatar_collection`` — runtime-configurable per tenant, so a host registers its own
    kinds through a plugin), ``shape`` the frame (people are round, organizations and artefacts rounded
    squares).  A request for an unregistered kind resolves with the generic ``initials`` look.
    """

    id: str
    title: str = ""
    collection: str = "initials"
    shape: str = "circle"  # circle | rounded

    def to_jsonable(self) -> dict[str, object]:
        return {"id": self.id, "title": self.title, "collection": self.collection, "shape": self.shape}


@dataclass(frozen=True, slots=True)
class AvatarRequest:
    """What a provider is asked to resolve an avatar from — only what the *row* knows.

    ``name`` is the entity's display label (the cell), ``seed`` what makes a generated avatar stable
    (default: the name), ``src`` an explicit image URL / ``data:`` URI, ``gravatar_hash`` the MD5 hex of a
    contact's email (never the email itself — a report must not carry addresses), ``domain`` an
    organization's host.  ``offline`` is set for untrusted documents and for ``avatar_network=False``:
    a provider that would reference a remote image must then decline.
    """

    name: str
    kind: str = "user"
    seed: str = ""
    src: str = ""
    gravatar_hash: str = ""
    domain: str = ""
    size: int = 24
    offline: bool = False


@dataclass(frozen=True, slots=True)
class Avatar:
    """A resolved avatar image: a URL (``network=True``) or a self-contained ``data:`` URI."""

    url: str
    provider: str
    network: bool = False

    def to_jsonable(self) -> dict[str, object]:
        return {"url": self.url, "provider": self.provider, "network": self.network}


#: ``(request, kind or None) -> Avatar | None`` — ``None`` declines (the chain moves on).
AvatarResolve = Callable[[AvatarRequest, "AvatarKind | None"], "Avatar | None"]


@dataclass(frozen=True, slots=True)
class AvatarProvider:
    """A source of avatars: explicit URL, Gravatar, a favicon/logo CDN, DiceBear, offline initials, …

    Providers are pure (a URL built from the request, no I/O) so they run anywhere a document renders.
    ``network=True`` marks one whose result references a remote image; the renderer never asks it in an
    ``offline`` request.  Order is the *chain's* business (``@ui.avatar(providers=…)``, else
    :data:`DEFAULT_AVATAR_CHAIN`), not the provider's.
    """

    id: str
    title: str
    resolve: AvatarResolve = field(compare=False, repr=False)
    summary: str = ""
    network: bool = True

    def to_jsonable(self) -> dict[str, object]:
        return {"id": self.id, "title": self.title, "summary": self.summary, "network": self.network}


#: The order a ``@ui.avatar`` column tries providers in when it names none: the row's own image first,
#: then identity services, then the kind's generated art, and always — last — offline initials, so every
#: entity ends up with *something*.
DEFAULT_AVATAR_CHAIN: tuple[str, ...] = ("src", "gravatar", "logodev", "favicon", "dicebear", "initials")


@dataclass(frozen=True, slots=True)
class Resources:
    """Every presentation resource a renderer can resolve — the indexes together.

    Built by :class:`~bdutils_mdtyparse.plugins.registry.PluginRegistry` and
    injected into :class:`~bdutils_mdtyparse.plugins.base.ConvertOptions`, so
    a converter never talks to the registry itself.
    """

    themes: Mapping[str, Theme] = field(default_factory=dict)
    icons: Mapping[str, Icon] = field(default_factory=dict)
    emojis: Mapping[str, Emoji] = field(default_factory=dict)
    layouts: Mapping[str, Layout] = field(default_factory=dict)
    avatar_providers: Mapping[str, AvatarProvider] = field(default_factory=dict)
    avatar_kinds: Mapping[str, AvatarKind] = field(default_factory=dict)

    def theme(self, theme_id: str | None = None) -> Theme | None:
        """Look up a theme by id — a plain id, or a host reference the renderer indexed here; ``None`` = default."""
        if theme_id is None:
            if not self.themes:
                return None
            return self.themes.get(DEFAULT_THEME_ID) or next(iter(self.themes.values()))
        return self.themes.get(theme_id)

    def layout(self, layout_id: str | None = None) -> Layout | None:
        """Look up a layout by id; ``None`` resolves the default (``narrow``)."""
        if layout_id is None:
            if not self.layouts:
                return None
            return self.layouts.get(DEFAULT_LAYOUT_ID) or next(iter(self.layouts.values()))
        return self.layouts.get(layout_id)

    def icon(self, name: str) -> Icon | None:
        return self.icons.get(name)

    def emoji(self, name: str) -> Emoji | None:
        return self.emojis.get(name.lstrip(":"))

    def avatar_kind(self, kind: str) -> AvatarKind | None:
        return self.avatar_kinds.get(kind)

    def avatars(self, request: AvatarRequest, chain: Sequence[str] | None = None) -> list[Avatar]:
        """Every avatar the *chain* yields for *request*, best first (providers that decline are skipped).

        The renderer shows the first and keeps the rest as layered fallbacks; unknown provider ids in a
        chain are ignored (a host that never registered ``logodev`` still renders), and an ``offline``
        request drops every ``network`` provider.
        """
        kind = self.avatar_kinds.get(request.kind)
        out: list[Avatar] = []
        for provider_id in chain or DEFAULT_AVATAR_CHAIN:
            provider = self.avatar_providers.get(provider_id)
            if provider is None or (request.offline and provider.network):
                continue
            avatar = provider.resolve(request, kind)
            if avatar is not None and (not request.offline or not avatar.network):
                out.append(avatar)
        return out

    def colors(self, theme_id: str | None, scheme: str = "auto") -> Mapping[str, str]:
        """The token map to render *theme_id* with, for the requested *scheme*.

        ``auto`` resolves to the light palette — the dark one travels
        alongside it as a ``prefers-color-scheme`` override — and a missing
        theme resolves to an empty map (the renderer's stylesheet then falls
        back to its own defaults).
        """
        theme = self.theme(theme_id)
        if theme is None:
            return {}
        wanted = SchemeKind.LIGHT if scheme == "auto" else SchemeKind(scheme)
        return dict(theme.scheme(wanted).tokens)


#: The id the built-in theme ships under, and the id a document gets when it
#: names none — a registry (built-ins included) always has it.
DEFAULT_THEME_ID = "default"

#: The layout a document or dataset gets when it names none.
DEFAULT_LAYOUT_ID = "narrow"


def is_valid_theme_id(theme_id: str) -> bool:
    """Whether *theme_id* is well-formed (existence is the registry's business)."""
    return bool(_ID_RE.match(theme_id))


def is_valid_glyph_name(name: str) -> bool:
    """Whether *name* is a well-formed icon name / emoji shortcode."""
    return bool(_GLYPH_RE.match(name))


def split_qualified(name: str) -> tuple[str | None, str]:
    """Split ``plugin-id:glyph`` into ``(plugin_id, glyph)``; bare names pass through."""
    if ":" in name:
        provider, _, glyph = name.partition(":")
        return provider, glyph
    return None, name


__all__ = [
    "COLOR_TOKENS",
    "DEFAULT_AVATAR_CHAIN",
    "DEFAULT_LAYOUT_ID",
    "DEFAULT_THEME_ID",
    "SCHEME_VALUES",
    "Avatar",
    "AvatarKind",
    "AvatarProvider",
    "AvatarRequest",
    "AvatarResolve",
    "ColorScheme",
    "Emoji",
    "Icon",
    "Layout",
    "Resources",
    "SchemeKind",
    "Theme",
    "ThemeRef",
    "is_valid_glyph_name",
    "is_valid_theme_id",
    "parse_theme_ref",
    "split_qualified",
]
