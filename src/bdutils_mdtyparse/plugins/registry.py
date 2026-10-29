"""Plugin registry — the index of everything the protocol can speak.

Built-in plugins register first (:mod:`bdutils_mdtyparse.plugins.std`),
then third-party plugins discovered through the entry-point group
``bdutils_mdtyparse.plugins``.  The registry owns four indexes:

* **plugins** — by id,
* **concepts** — the composed taxonomy (``ui.check`` → provided by ``mdty.web``),
* **syntaxes** — every declared syntax, indexed by id, extension and MIME,
* **blocks** — every declared block type, with its property DSL and renderers,
* **kinds** — every declared document kind (§10.14).

Registration is strict where mistakes are silent otherwise: plugin ids,
concept ids, syntax ids and block ids must be unique (order-dependent
shadowing is a bug, not a policy).  Cross-plugin links — a block rendering
into a target, a converter writing a syntax — are checked by :meth:`problems`
so registration order never matters.
"""

import re
from collections.abc import Mapping
from dataclasses import replace
from importlib.metadata import entry_points

from loguru import logger

from ..exceptions import MdtyConversionError
from ..kinds import DocumentKind
from ..language.models import Block, Dataset, Document
from ..language.parser import BLOCK_TYPE_RE
from ..protocol import PROTOCOL_VERSION, Support
from ..vocabulary import Taxonomy
from ..vocabulary.resources import (
    DEFAULT_LAYOUT_ID,
    DEFAULT_THEME_ID,
    AvatarKind,
    AvatarProvider,
    Emoji,
    Icon,
    Layout,
    Resources,
    Theme,
    is_valid_glyph_name,
    is_valid_theme_id,
    parse_theme_ref,
    split_qualified,
)
from .base import (
    BlockRenderer,
    BlockType,
    Converter,
    ConvertOptions,
    MdtyPlugin,
    Syntax,
)

#: Entry-point group third-party plugins register under.
ENTRY_POINT_GROUP = "bdutils_mdtyparse.plugins"

#: Ids the grammar itself owns (a fence info string starting with ``embed`` is
#: an embed request, §10.5; one starting with ``template`` declares a
#: template, §10.6) — neither a syntax nor a block may claim them.
RESERVED_IDS = frozenset({"embed", "template"})

_PLUGIN_ID_RE = re.compile(r"^[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)*$")
_TARGET_RE = re.compile(r"^[a-z][a-z0-9-]*$")


class PluginRegistry:
    """Plugins indexed by id, plus their taxonomy, syntaxes, blocks and converters."""

    def __init__(self) -> None:
        self._plugins: dict[str, MdtyPlugin] = {}
        # Concepts arrive *only* through plugin registration — built-in packs
        # included (``mdty.core`` provides ``core.*``, ``mdty.web`` the web
        # domains).  One path means no pack can be registered twice.
        self._taxonomy = Taxonomy()
        self._syntaxes: dict[str, tuple[Syntax, str]] = {}
        self._extensions: dict[str, str] = {}
        self._mimes: dict[str, str] = {}
        self._blocks: dict[str, tuple[BlockType, str]] = {}
        self._targets: dict[str, str] = {}
        self._kinds: dict[str, tuple[DocumentKind, str]] = {}
        # Presentation resources (§10.7).  Unqualified names resolve in
        # registration order — the first provider that declares a name owns
        # it — while ``plugin-id:name`` always addresses one provider exactly.
        self._themes: dict[str, tuple[Theme, str]] = {}
        self._icons: dict[str, tuple[Icon, str]] = {}
        self._emojis: dict[str, tuple[Emoji, str]] = {}
        self._layouts: dict[str, tuple[Layout, str]] = {}
        self._avatar_providers: dict[str, tuple[AvatarProvider, str]] = {}
        self._avatar_kinds: dict[str, tuple[AvatarKind, str]] = {}

    # ── Registration ────────────────────────────────────────────────────

    def register(self, plugin: MdtyPlugin) -> None:
        """Register *plugin*, validating its declarations.

        Raises :class:`ValueError` — a registry problem is a programming
        error in the plugin, not a document problem.  ``syntaxes`` and
        ``blocks`` are read defensively so converter-only plugins written
        against an earlier protocol version still register.
        """
        plugin_id = plugin.info.id
        if not _PLUGIN_ID_RE.match(plugin_id):
            raise ValueError(f"invalid plugin id {plugin_id!r}")
        if plugin_id in self._plugins:
            raise ValueError(f"duplicate plugin id {plugin_id!r}")
        support = getattr(plugin.info, "support", None)
        if not isinstance(support, Support):
            raise ValueError(
                f"plugin {plugin_id!r}: no protocol support declared — set PluginInfo.support "
                "(e.g. Support('1.0')), see bdutils_mdtyparse.protocol"
            )
        rejection = support.rejection(PROTOCOL_VERSION)
        if rejection is not None:
            label = (
                "declares an invalid protocol range"
                if support.check() is not None
                else f"does not support protocol {PROTOCOL_VERSION}"
            )
            raise ValueError(f"plugin {plugin_id!r} {label}: {rejection}")
        for syntax in getattr(plugin, "syntaxes", ()):
            self._add_syntax(syntax, plugin_id)
        for block in getattr(plugin, "blocks", ()):
            self._add_block(block, plugin_id)
        for theme in getattr(plugin, "themes", ()):
            self._add_theme(theme, plugin_id)
        for icon in getattr(plugin, "icons", ()):
            self._add_icon(icon, plugin_id)
        for emoji in getattr(plugin, "emojis", ()):
            self._add_emoji(emoji, plugin_id)
        for layout in getattr(plugin, "layouts", ()):
            self._add_layout(layout, plugin_id)
        for kind in getattr(plugin, "kinds", ()):
            self._add_kind(kind, plugin_id)
        for provider in getattr(plugin, "avatar_providers", ()):
            self._add_avatar_provider(provider, plugin_id)
        for avatar_kind in getattr(plugin, "avatar_kinds", ()):
            self._add_avatar_kind(avatar_kind, plugin_id)
        for concept in plugin.concepts:
            self._taxonomy.add(concept, provider=plugin_id)
        for target in plugin.converters:
            if not _TARGET_RE.match(target):
                raise ValueError(f"plugin {plugin_id!r}: invalid converter target {target!r}")
            owner = self._targets.get(target)
            if owner is not None:
                raise ValueError(
                    f"plugin {plugin_id!r}: converter target {target!r} already provided by {owner!r}"
                )
            self._targets[target] = plugin_id
        self._plugins[plugin_id] = plugin

    def _add_syntax(self, syntax: Syntax, provider: str) -> None:
        if not _TARGET_RE.match(syntax.id):
            raise ValueError(f"plugin {provider!r}: invalid syntax id {syntax.id!r}")
        if syntax.id in RESERVED_IDS:
            raise ValueError(f"plugin {provider!r}: syntax id {syntax.id!r} is reserved by the grammar")
        if syntax.id in self._syntaxes:
            raise ValueError(
                f"plugin {provider!r}: syntax {syntax.id!r} already declared by "
                f"{self._syntaxes[syntax.id][1]!r}"
            )
        if "/" not in syntax.mime:
            raise ValueError(f"syntax {syntax.id!r}: mime type {syntax.mime!r} must contain '/'")
        for extension in syntax.extensions:
            if not extension.startswith(".") or len(extension) < 2:
                raise ValueError(f"syntax {syntax.id!r}: invalid extension {extension!r}")
            key = extension[1:].lower()
            owner = self._extensions.get(key)
            if owner is not None:
                raise ValueError(
                    f"plugin {provider!r}: extension {extension!r} already claimed by syntax {owner!r}"
                )
            self._extensions[key] = syntax.id
        self._mimes.setdefault(syntax.mime.lower(), syntax.id)
        self._syntaxes[syntax.id] = (syntax, provider)

    def _add_block(self, block: BlockType, provider: str) -> None:
        if not BLOCK_TYPE_RE.match(block.id):
            raise ValueError(f"plugin {provider!r}: invalid block id {block.id!r}")
        if block.id in RESERVED_IDS:
            raise ValueError(f"plugin {provider!r}: block id {block.id!r} is reserved by the grammar")
        if block.id in self._blocks:
            raise ValueError(
                f"plugin {provider!r}: block {block.id!r} already declared by {self._blocks[block.id][1]!r}"
            )
        self._blocks[block.id] = (block, provider)

    def _add_kind(self, kind: DocumentKind, provider: str) -> None:
        rejection = kind.rejection()
        if rejection is not None:
            raise ValueError(f"plugin {provider!r}: kind {kind.id!r}: {rejection}")
        owner = self._kinds.get(kind.id)
        if owner is not None:
            raise ValueError(f"plugin {provider!r}: kind {kind.id!r} already declared by {owner[1]!r}")
        self._kinds[kind.id] = (kind, provider)

    def _add_theme(self, theme: Theme, provider: str) -> None:
        if not is_valid_theme_id(theme.id):
            raise ValueError(f"plugin {provider!r}: invalid theme id {theme.id!r}")
        owner = self._themes.get(theme.id)
        if owner is not None:
            raise ValueError(f"plugin {provider!r}: theme {theme.id!r} already provided by {owner[1]!r}")
        self._themes[theme.id] = (theme, provider)

    def _add_icon(self, icon: Icon, provider: str) -> None:
        if not is_valid_glyph_name(icon.name):
            raise ValueError(f"plugin {provider!r}: invalid icon name {icon.name!r}")
        if not icon.svg.strip():
            raise ValueError(f"plugin {provider!r}: icon {icon.name!r} has no markup")
        self._icons.setdefault(icon.name, (icon, provider))

    def _add_emoji(self, emoji: Emoji, provider: str) -> None:
        if not emoji.char:
            raise ValueError(f"plugin {provider!r}: emoji {emoji.name!r} has no character")
        for name in emoji.names:
            if not is_valid_glyph_name(name):
                raise ValueError(f"plugin {provider!r}: invalid emoji shortcode {name!r}")
            owner = self._emojis.get(name)
            if owner is not None and owner[1] == provider:
                raise ValueError(f"plugin {provider!r}: emoji shortcode {name!r} declared twice")
            self._emojis.setdefault(name, (emoji, provider))

    def _add_avatar_provider(self, provider_: AvatarProvider, provider: str) -> None:
        if not is_valid_theme_id(provider_.id):
            raise ValueError(f"plugin {provider!r}: invalid avatar provider id {provider_.id!r}")
        owner = self._avatar_providers.get(provider_.id)
        if owner is not None:
            raise ValueError(
                f"plugin {provider!r}: avatar provider {provider_.id!r} already provided by {owner[1]!r}"
            )
        self._avatar_providers[provider_.id] = (provider_, provider)

    def _add_avatar_kind(self, kind: AvatarKind, provider: str) -> None:
        if not kind.id.strip() or not kind.collection.strip():
            raise ValueError(f"plugin {provider!r}: avatar kind {kind.id!r} needs an id and a collection")
        # First provider wins, like icons: a host plugin loaded after the std pack cannot silently
        # re-skin a built-in kind (register under a new id instead).
        self._avatar_kinds.setdefault(kind.id, (kind, provider))

    def _add_layout(self, layout: Layout, provider: str) -> None:
        if not is_valid_theme_id(layout.id):
            raise ValueError(f"plugin {provider!r}: invalid layout id {layout.id!r}")
        owner = self._layouts.get(layout.id)
        if owner is not None:
            raise ValueError(f"plugin {provider!r}: layout {layout.id!r} already provided by {owner[1]!r}")
        self._layouts[layout.id] = (layout, provider)

    def load_entry_points(self) -> list[str]:
        """Register third-party plugins; returns the plugin ids that loaded.

        A broken entry point is logged and skipped — one bad third-party
        package must not take the CLI down. That covers a publisher that fails
        to import *and* one whose attribute is not a plugin at all (a bare
        object, a missing ``info``): both are reported and passed over.
        """
        loaded: list[str] = []
        for entry in entry_points(group=ENTRY_POINT_GROUP):
            try:
                plugin = entry.load()
            except Exception as exc:
                logger.warning("plugin entry point {} failed to load: {}", entry.name, exc)
                continue
            try:
                self.register(plugin)
            except (AttributeError, TypeError, ValueError) as exc:
                # A publisher that does not hand back a plugin (a bare object, a wrong shape) is rejected here
                # with the same consequence as one that declares something invalid: skip it, keep the registry.
                logger.warning("plugin entry point {} rejected: {}", entry.name, exc)
                continue
            loaded.append(plugin.info.id)
        return loaded

    def problems(self) -> list[str]:
        """Integrity problems across indexes (empty = consistent).

        Checks the taxonomy, that every converter writes a declared syntax,
        that every block renderer targets a converter that exists, and that
        the theme a renderer falls back to is actually usable (§10.7).
        """
        problems = list(self._taxonomy.check())
        for target, provider in sorted(self._targets.items()):
            if target not in self._syntaxes:
                problems.append(f"converter {target!r} ({provider}) does not write a declared syntax")
        if self._themes and DEFAULT_THEME_ID not in self._themes:
            problems.append(
                f"no {DEFAULT_THEME_ID!r} theme: a document that names no theme has nothing to fall back to"
            )
        if self._layouts and DEFAULT_LAYOUT_ID not in self._layouts:
            problems.append(
                f"no {DEFAULT_LAYOUT_ID!r} layout: a document that names no layout has nothing to "
                "fall back to"
            )
        for theme_id, (theme, provider) in sorted(self._themes.items()):
            for scheme in (theme.light, theme.dark):
                if scheme is None:
                    continue
                missing = scheme.missing()
                if missing:
                    problems.append(
                        f"theme {theme_id!r} ({provider}) is missing colour tokens in its "
                        f"{scheme.kind.value} scheme: {', '.join(missing)}"
                    )
        for kind_id, (kind, provider) in sorted(self._kinds.items()):
            for spec in kind.sections:
                for block_id in spec.blocks:
                    if block_id not in self._blocks:
                        problems.append(
                            f"kind {kind_id!r} ({provider}) allows block {block_id!r} in "
                            f"{spec.name!r}, which no plugin declares"
                        )
            for target in kind.targets:
                if target not in self._targets:
                    problems.append(
                        f"kind {kind_id!r} ({provider}) targets {target!r}, which is not a converter target"
                    )
        for block_id, (entry, provider) in sorted(self._blocks.items()):
            if block_id in self._syntaxes:
                problems.append(
                    f"block {block_id!r} ({provider}) shares its id with the syntax declared by "
                    f"{self._syntaxes[block_id][1]!r} — fence info strings are one namespace"
                )
            for target in sorted(entry.renderers):
                if target not in self._targets:
                    problems.append(
                        f"block {block_id!r} ({provider}) renders for {target!r}, "
                        "which is not a converter target"
                    )
        return problems

    # ── Introspection ───────────────────────────────────────────────────

    @property
    def taxonomy(self) -> Taxonomy:
        """The composed concept index (built-ins + plugins)."""
        return self._taxonomy

    def plugins(self) -> tuple[MdtyPlugin, ...]:
        """Registered plugins, in registration order."""
        return tuple(self._plugins.values())

    def get(self, plugin_id: str) -> MdtyPlugin | None:
        """Look up a plugin by id."""
        return self._plugins.get(plugin_id)

    def support(self, plugin_id: str) -> Support | None:
        """The protocol range *plugin_id* declared (``None`` when unknown)."""
        entry = self._plugins.get(plugin_id)
        return getattr(entry.info, "support", None) if entry is not None else None

    def targets(self) -> Mapping[str, str]:
        """Converter target → providing plugin id."""
        return dict(self._targets)

    # ── Presentation resources (§10.7) ───────────────────────────────────

    def themes(self) -> tuple[Theme, ...]:
        """Every provided theme, id-sorted."""
        return tuple(theme for theme, _ in (self._themes[key] for key in sorted(self._themes)))

    def theme(self, theme_id: str) -> Theme | None:
        """Look up a theme by id."""
        entry = self._themes.get(theme_id)
        return entry[0] if entry else None

    def theme_provider(self, theme_id: str) -> str | None:
        """The plugin that provides *theme_id*."""
        entry = self._themes.get(theme_id)
        return entry[1] if entry else None

    def icons(self) -> tuple[Icon, ...]:
        """Every icon, name-sorted (each name once — first provider wins)."""
        return tuple(icon for icon, _ in (self._icons[key] for key in sorted(self._icons)))

    def icon(self, name: str) -> Icon | None:
        """Look up an icon by name, or by ``plugin-id:name`` for an exact provider."""
        provider, glyph = split_qualified(name)
        if provider is not None:
            entry = self._icons.get(glyph)
            return entry[0] if entry is not None and entry[1] == provider else None
        entry = self._icons.get(glyph)
        return entry[0] if entry else None

    def emojis(self) -> tuple[Emoji, ...]:
        """Every emoji (each shortcode once — first provider wins)."""
        seen: dict[str, Emoji] = {}
        for key in sorted(self._emojis):
            entry = self._emojis[key]
            seen.setdefault(entry[0].name, entry[0])
        return tuple(seen[key] for key in sorted(seen))

    def emoji(self, name: str) -> Emoji | None:
        """Look up an emoji by shortcode (``rocket``, ``:rocket:``, ``+1``)."""
        provider, shortcode = split_qualified(name.lstrip(":").rstrip(":"))
        entry = self._emojis.get(shortcode)
        if entry is None or (provider is not None and entry[1] != provider):
            return None
        return entry[0]

    def layouts(self) -> tuple[Layout, ...]:
        """Every provided layout, id-sorted."""
        return tuple(layout for layout, _ in (self._layouts[key] for key in sorted(self._layouts)))

    def layout(self, layout_id: str) -> Layout | None:
        """Look up a layout by id."""
        entry = self._layouts.get(layout_id)
        return entry[0] if entry else None

    def layout_provider(self, layout_id: str) -> str | None:
        """The plugin that provides *layout_id*."""
        entry = self._layouts.get(layout_id)
        return entry[1] if entry else None

    def avatar_providers(self) -> tuple[AvatarProvider, ...]:
        """Every avatar provider, id-sorted."""
        return tuple(p for p, _ in (self._avatar_providers[k] for k in sorted(self._avatar_providers)))

    def avatar_provider(self, provider_id: str) -> AvatarProvider | None:
        entry = self._avatar_providers.get(provider_id)
        return entry[0] if entry else None

    def avatar_provider_owner(self, provider_id: str) -> str | None:
        """The plugin that provides the avatar provider *provider_id*."""
        entry = self._avatar_providers.get(provider_id)
        return entry[1] if entry else None

    def avatar_kinds(self) -> tuple[AvatarKind, ...]:
        """Every avatar kind, id-sorted."""
        return tuple(k for k, _ in (self._avatar_kinds[i] for i in sorted(self._avatar_kinds)))

    def resources(self) -> Resources:
        """The theme/icon/emoji/layout/avatar indexes together — what converters receive."""
        return Resources(
            themes={theme.id: theme for theme, _ in self._themes.values()},
            icons={icon.name: icon for icon, _ in self._icons.values()},
            emojis={name: emoji for name, (emoji, _) in self._emojis.items()},
            layouts={layout.id: layout for layout, _ in self._layouts.values()},
            avatar_providers={pid: p for pid, (p, _) in self._avatar_providers.items()},
            avatar_kinds={kid: k for kid, (k, _) in self._avatar_kinds.items()},
        )

    # ── Syntaxes ────────────────────────────────────────────────────────

    def syntaxes(self) -> tuple[Syntax, ...]:
        """Every declared syntax, id-sorted."""
        return tuple(syntax for syntax, _ in (self._syntaxes[key] for key in sorted(self._syntaxes)))

    def syntax(self, token: str) -> Syntax | None:
        """Resolve a syntax by **id**, **extension** (``.md``) or **MIME** (``text/markdown``)."""
        text = token.strip()
        if not text:
            return None
        if text in self._syntaxes:
            return self._syntaxes[text][0]
        if text.startswith("."):
            found = self._extensions.get(text[1:].lower())
            return self._syntaxes[found][0] if found else None
        if "/" in text:
            found = self._mimes.get(text.lower())
            return self._syntaxes[found][0] if found else None
        return None

    def syntax_provider(self, syntax_id: str) -> str | None:
        """The plugin that declared *syntax_id*."""
        entry = self._syntaxes.get(syntax_id)
        return entry[1] if entry else None

    def resolve_target(self, token: str) -> str:
        """Resolve a CLI/converter target to a converter target name.

        Accepts the target id, or any declared syntax addressed by id,
        extension or MIME.  Raises :class:`MdtyConversionError` that tells
        the difference between "no such syntax" and "declared, but no
        installed plugin converts to it".
        """
        if token in self._targets:
            return token
        known = ", ".join(sorted(self._targets)) or "none"
        syntax = self.syntax(token)
        if syntax is None:
            raise MdtyConversionError(f"unknown target or syntax {token!r} (converters: {known})")
        if syntax.id in self._targets:
            return syntax.id
        raise MdtyConversionError(
            f"syntax {syntax.id!r} ({syntax.mime}) is declared, but no installed plugin converts to it "
            f"(converters: {known})"
        )

    # ── Kinds ───────────────────────────────────────────────────────────

    def kinds(self) -> tuple[DocumentKind, ...]:
        """Every declared document kind, id-sorted."""
        return tuple(kind for kind, _ in (self._kinds[key] for key in sorted(self._kinds)))

    def kind(self, kind_id: str) -> DocumentKind | None:
        """Look up a declared kind by id."""
        entry = self._kinds.get(kind_id)
        return entry[0] if entry else None

    def kind_provider(self, kind_id: str) -> str | None:
        """The plugin that declared *kind_id*."""
        entry = self._kinds.get(kind_id)
        return entry[1] if entry else None

    # ── Blocks ──────────────────────────────────────────────────────────

    def blocks(self) -> tuple[BlockType, ...]:
        """Every declared block type, id-sorted."""
        return tuple(block for block, _ in (self._blocks[key] for key in sorted(self._blocks)))

    def block(self, block_id: str) -> BlockType | None:
        """Look up a declared block type by id."""
        entry = self._blocks.get(block_id)
        return entry[0] if entry else None

    def block_provider(self, block_id: str) -> str | None:
        """The plugin that declared *block_id*."""
        entry = self._blocks.get(block_id)
        return entry[1] if entry else None

    def render_block(
        self,
        block: Block,
        dataset: Dataset,
        target: str,
        options: ConvertOptions,
    ) -> str | None:
        """Render *block* in *target*, or ``None`` when nobody does.

        Unknown block types and unhandled targets are forward-compatible:
        the document still converts, the block is simply left out.
        """
        entry = self._blocks.get(block.type)
        if entry is None:
            return None
        renderer: BlockRenderer | None = entry[0].renderers.get(target)
        if renderer is None:
            return None
        return renderer(block, dataset, options)

    # ── Conversion ──────────────────────────────────────────────────────

    def converter(self, target: str) -> Converter:
        """The converter for *target*.

        Raises :class:`MdtyConversionError` (message lists the alternatives)
        when no plugin provides that target.
        """
        plugin_id = self._targets.get(target)
        if plugin_id is None:
            known = ", ".join(sorted(self._targets)) or "none"
            raise MdtyConversionError(f"unknown conversion target {target!r} (available: {known})")
        return self._plugins[plugin_id].converters[target]

    def convert(
        self,
        doc: Document,
        target: str,
        *,
        options: ConvertOptions | None = None,
    ) -> str | bytes:
        """Run *target*'s converter over *doc*.

        Returns text, or bytes for a binary target (a plugin may hand the
        document to a document tool — §10.12).  The registry injects its own
        block dispatcher into the options, so a converter composes blocks it
        does not own (``options.render_block``) without importing this
        module, plus the presentation resources a renderer resolves themes
        and glyphs with (§10.7).  Theme and scheme resolve from the caller's
        options first, then the document's metadata, then the default theme.
        """
        resolved = self.resolve_target(target)
        opts = options or ConvertOptions()
        if opts.render_block is None:
            opts = replace(
                opts,
                render_block=lambda block, dataset, tgt: self.render_block(block, dataset, tgt, opts),
            )
        if opts.resolve_syntax is None:
            opts = replace(opts, resolve_syntax=self.syntax)
        theme = opts.theme or self._document_theme(doc) or DEFAULT_THEME_ID
        opts = replace(
            opts,
            resources=self._resources_for(theme, opts),
            theme=theme,
            scheme=opts.scheme if opts.scheme != "auto" else (self._document_scheme(doc) or "auto"),
            layout=opts.layout or self._document_layout(doc) or DEFAULT_LAYOUT_ID,
        )
        return self.converter(resolved)(doc, opts)

    def _resources_for(self, theme: str, opts: ConvertOptions) -> Resources:
        """The resources for this render: the registry's, plus the palette a HOST resolves for *theme*.

        A reference (``design:acme-solar@1.2.0``) is the host's own theme, indexed under the id as written so
        the converter's lookup finds it; without a resolver, or when it answers ``None``, the id stays unknown
        and the render falls back to the default theme — validation reports it exactly like an unknown id."""
        resources = self.resources()
        reference = parse_theme_ref(theme)
        if reference is None or opts.theme_resolver is None:
            return resources
        resolved = opts.theme_resolver(reference)
        if resolved is None:
            return resources
        return replace(resources, themes={**resources.themes, reference.text: resolved})

    @staticmethod
    def _document_theme(doc: Document) -> str | None:
        """The first ``> theme:`` a document declares, if any."""
        for ds in doc.datasets:
            if ds.metadata is not None and ds.metadata.theme:
                return ds.metadata.theme
        return None

    @staticmethod
    def _document_layout(doc: Document) -> str | None:
        """The first ``> layout:`` a document declares, if any."""
        for ds in doc.datasets:
            if ds.metadata is not None and ds.metadata.layout:
                return ds.metadata.layout
        return None

    @staticmethod
    def _document_scheme(doc: Document) -> str | None:
        """The first ``> scheme:`` a document declares, if any."""
        for ds in doc.datasets:
            if ds.metadata is not None and ds.metadata.scheme:
                return ds.metadata.scheme
        return None


_REGISTRY: PluginRegistry | None = None


def default_registry(*, load_plugins: bool = True) -> PluginRegistry:
    """The process-wide registry: the standard plugins (+ entry points, once).

    Loading the standard set is this function's decision, not the registry's:
    ``PluginRegistry`` only knows the extension API, so a caller that wants a
    different world builds one out of :mod:`.core` and whatever else it picks.
    """
    global _REGISTRY
    if _REGISTRY is None:
        from .std import standard_plugins

        registry = PluginRegistry()
        for plugin in standard_plugins():
            registry.register(plugin)
        problems = registry.problems()
        if problems:
            raise RuntimeError("inconsistent plugin registry: " + "; ".join(problems))
        if load_plugins:
            registry.load_entry_points()
        _REGISTRY = registry
    return _REGISTRY


def reset_registry() -> None:
    """Drop the cached registry (tests, or after installing a plugin)."""
    global _REGISTRY
    _REGISTRY = None


__all__ = [
    "ENTRY_POINT_GROUP",
    "RESERVED_IDS",
    "PluginRegistry",
    "default_registry",
    "reset_registry",
]
