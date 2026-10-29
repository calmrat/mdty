"""Plugin protocol — what a plugin contributes to the protocol.

A plugin is a small, self-describing object. It may contribute any combination of:

``concepts``
    :class:`~bdutils_mdtyparse.vocabulary.concepts.Concept` entries — the taxonomy
    vocabulary annotations (§10) are written in.
``syntaxes``
    :class:`Syntax` declarations — a syntax is a language/format (``mdty``,
    ``md``, ``html``, ``csv``, ``pdf`` …) with its MIME type and file
    extensions, so conversions and targets resolve by *id, extension or
    MIME*, and the registry knows every syntax the system speaks.
``blocks``
    :class:`BlockType` declarations — named document components
    (``timeline``, ``pricing-table`` …) with their property DSL and, per
    converter target, a renderer.
``converters``
    named targets → callables turning a parsed :class:`~bdutils_mdtyparse.models.Document`
    into that syntax.
``kinds``
    :class:`~bdutils_mdtyparse.kinds.DocumentKind` declarations — the shape a
    document declares itself to have (§10.14), checked by validation.

There is no privileged core: the built-ins (``mdty.core``, ``mdty.markdown``,
``mdty.web``, ``mdty.docs``) register exactly like third-party plugins through
:mod:`bdutils_mdtyparse.plugins.registry`.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol, runtime_checkable

from ..kinds import DocumentKind
from ..language.limits import ParseLimits, limits_for
from ..language.models import Block, Dataset, Document
from ..protocol import Support
from ..vocabulary import Concept, Param
from ..vocabulary.resources import (
    AvatarKind,
    AvatarProvider,
    Emoji,
    Icon,
    Layout,
    Resources,
    Theme,
    ThemeRef,
)


@dataclass(frozen=True, slots=True)
class ConvertOptions:
    """Caller-provided knobs shared by all converters."""

    title: str | None = None
    """Override the document title (renderers that have one)."""

    keep_types: bool = False
    """Write the typed header row instead of labels — the `md` target's round-trip switch (§6.1).

    With it, ``| name: type "Label" |`` is written per column exactly as :func:`~bdutils_mdtyparse.language.writer.write_column`
    writes it, so the Markdown re-parses to the same columns (types, ranges, enums, labels and annotations
    survive); without it a column is headed by its label and the schema is dropped. Other targets ignore it.
    """

    standalone: bool = True
    """Emit self-contained output (``html``: a full page with styles)."""

    theme: str | None = None
    """Theme to render with — a provided id (``default``, ``contrast``…), or a host reference
    (``design:acme-solar@1.2.0``) when :attr:`theme_resolver` is set; ``None`` = the document's or the default."""

    theme_resolver: ThemeResolver | None = field(default=None, compare=False, repr=False)
    """Resolve a theme the document *references* but no plugin provides (§10.7): the host's own palettes.

    Called once per render, only for a reference (a plain id is a registry lookup); ``None`` — the reference
    nobody resolves — falls back to the default theme, and validation reports it as unknown either way."""

    scheme: str = "auto"
    """``auto`` follows ``prefers-color-scheme``; ``light``/``dark`` force a palette (§10.7)."""

    avatar_network: bool = True
    """Let ``@ui.avatar`` reference remote images (Gravatar, DiceBear, favicon/logo CDNs, explicit URLs).

    ``False`` — and always for an ``untrusted`` document — keeps avatars self-contained: only ``data:`` URIs
    and the generated offline initials render, so the page makes no third-party request."""

    htmx: bool = True
    """Wire the html target for htmx — runtime included, ``hx-*`` on server-backed components."""

    untrusted: bool = False
    """Render a document that came from a user (SPEC §15.2): nothing executes and nothing is fetched.

    No ``embed(html|svg|js)`` is inlined (html and js become inert code blocks, svg an ``<img>``
    data URI), no raw HTML passes through, images are inlined only as data URIs of an allow-listed
    MIME type under the render limits, no script or remote runtime is emitted (no htmx), and a
    standalone page carries a restrictive Content-Security-Policy. A target that cannot honour this
    (the reveal deck loads a remote runtime) refuses with a conversion error."""

    limits: ParseLimits | None = field(default=None, compare=False, repr=False)
    """The bounds to render under; ``None`` = the preset for :attr:`untrusted`."""

    layout: str | None = None
    """Page layout id (``narrow``, ``wide``, ``grid``, …); ``None`` = the document's or the default."""

    resources: Resources | None = field(default=None, compare=False, repr=False)
    """Injected by the registry: themes, icons and emoji a renderer resolves (§10.7)."""

    render_block: RenderBlock | None = field(default=None, compare=False, repr=False)
    """Injected by the registry: render a block in the target this converter writes."""

    resolve_syntax: ResolveSyntax | None = field(default=None, compare=False, repr=False)
    """Injected by the registry: look up a declared syntax by id (embeds, §10.5)."""

    @property
    def effective_limits(self) -> ParseLimits:
        """The limits in force: the caller's, else the preset for the trust level."""
        return self.limits if self.limits is not None else limits_for(untrusted=self.untrusted)

    @property
    def htmx_active(self) -> bool:
        """Whether the page is wired for htmx — never for an untrusted document (it is a script runtime)."""
        return self.htmx and not self.untrusted


#: A converter: parsed document + options → rendered text, or **bytes** for
#: binary targets (``pdf``, ``docx``, ``xlsx`` — another package's plugin may shell out to a
#: document tool, §10.12).  The CLI writes bytes to ``--out``/``stdout.buffer``.
Converter = Callable[[Document, ConvertOptions], str | bytes]

#: Callbacks a converter uses to compose blocks it does not own itself.
RenderBlock = Callable[[Block, Dataset, str], str | None]

#: Registry-injected syntax lookup (id → Syntax), used to type embedded content.
ResolveSyntax = Callable[[str], "Syntax | None"]

#: Host-supplied theme lookup, for a document that references a palette only the host knows (§10.7):
#: ``design:acme-solar@1.2.0`` → the host's theme, or ``None`` when it does not resolve.
ThemeResolver = Callable[[ThemeRef], "Theme | None"]

#: A block renderer, declared by the block's plugin for one target.
BlockRenderer = Callable[[Block, Dataset, ConvertOptions], str | None]


class SyntaxKind(StrEnum):
    """What a syntax *is*, for registry listings and target resolution."""

    MARKUP = "markup"
    TEXT = "text"
    CODE = "code"
    STRUCTURED = "structured"
    DOCUMENT = "document"
    IMAGE = "image"
    BINARY = "binary"


@dataclass(frozen=True, slots=True)
class Syntax:
    """A declared syntax: identity, MIME type, file extensions, its DSL.

    Declaring a syntax makes it addressable — ``--to md``, ``--to .md`` and
    ``--to text/markdown`` all resolve to the same syntax.  A converter may
    only write a *declared* syntax (the registry enforces that), but a
    syntax may be declared without a local converter: the vocabulary is
    complete, and whichever plugin brings the converter makes it usable.
    """

    id: str
    mime: str
    kind: SyntaxKind = SyntaxKind.MARKUP
    extensions: tuple[str, ...] = ()
    summary: str = ""
    dsl: str = ""
    """How the syntax is written (one line; documentation, not enforcement)."""


@dataclass(frozen=True, slots=True)
class BlockType:
    """A declared block type: a component writers can embed and bind to data.

    The block body is a ``key: value`` property list (§10); ``properties``
    declares which keys are accepted (reusing the taxonomy's
    :class:`~bdutils_mdtyparse.vocabulary.concepts.Param`), and ``renderers``
    maps a converter target to the function that renders it there.
    """

    id: str
    title: str
    summary: str = ""
    dsl: str = ""
    properties: tuple[Param, ...] = ()
    renderers: Mapping[str, BlockRenderer] = field(default_factory=dict)

    def property(self, name: str) -> Param | None:
        """Look up a declared property by name."""
        return next((p for p in self.properties if p.name == name), None)


@dataclass(frozen=True, slots=True)
class PluginInfo:
    """Identity of a plugin, and the protocol range it supports.

    ``support`` is **required knowledge, defaulted for convenience**: every
    extension/connector declares the protocol versions it works with
    (``>= minimum``, optionally pinned) — see
    :mod:`bdutils_mdtyparse.protocol`.  The registry refuses a plugin whose
    range does not cover this build's
    :data:`~bdutils_mdtyparse.protocol.PROTOCOL_VERSION`.
    """

    id: str
    title: str
    summary: str = ""
    version: str = "1.0"
    """The plugin's own version (independent of the protocol version)."""
    support: Support = field(default_factory=Support)
    """Protocol range — ``>=1.0`` unless the plugin declares (or pins) otherwise."""


@runtime_checkable
class MdtyPlugin(Protocol):
    """Structural contract every plugin satisfies.

    Members are read-only properties, so a frozen dataclass
    (:class:`SimplePlugin`) and a plain object both satisfy it.
    ``syntaxes`` and ``blocks`` are optional in practice: the registry reads
    them defensively, so converter-only plugins from an earlier protocol
    version still register.
    """

    @property
    def info(self) -> PluginInfo: ...

    @property
    def concepts(self) -> tuple[Concept, ...]: ...

    @property
    def syntaxes(self) -> tuple[Syntax, ...]: ...

    @property
    def blocks(self) -> tuple[BlockType, ...]: ...

    @property
    def themes(self) -> tuple[Theme, ...]: ...

    @property
    def icons(self) -> tuple[Icon, ...]: ...

    @property
    def emojis(self) -> tuple[Emoji, ...]: ...

    @property
    def layouts(self) -> tuple[Layout, ...]: ...

    @property
    def converters(self) -> Mapping[str, Converter]: ...

    @property
    def kinds(self) -> tuple[DocumentKind, ...]: ...

    # ``avatar_providers`` / ``avatar_kinds`` are optional — the registry reads them defensively, so a
    # plugin written before they existed still registers (see ``PluginRegistry.register``).


@dataclass(frozen=True, slots=True)
class SimplePlugin:
    """A plain plugin implementation — enough for any single-kind pack."""

    info: PluginInfo
    concepts: tuple[Concept, ...] = ()
    syntaxes: tuple[Syntax, ...] = ()
    blocks: tuple[BlockType, ...] = ()
    themes: tuple[Theme, ...] = ()
    """Palettes this plugin provides (§10.7) — indexed by the registry."""
    icons: tuple[Icon, ...] = ()
    """Icon set: 24x24 ``currentColor`` glyphs, by name."""
    emojis: tuple[Emoji, ...] = ()
    """Emoji shortcodes and their aliases."""
    layouts: tuple[Layout, ...] = ()
    """Layouts this plugin provides — container CSS, by id (§10.10)."""
    avatar_providers: tuple[AvatarProvider, ...] = ()
    """Avatar sources (explicit URL, Gravatar, logo/favicon CDNs, DiceBear, initials …) — pure URL builders (§10.7)."""
    avatar_kinds: tuple[AvatarKind, ...] = ()
    """Entity kinds and their default avatar look (DiceBear collection, frame shape)."""
    kinds: tuple[DocumentKind, ...] = ()
    """Document kinds this plugin provides — the declared shapes validation checks against (§10.14)."""
    converters: Mapping[str, Converter] = field(default_factory=dict)


__all__ = [
    "BlockRenderer",
    "BlockType",
    "ConvertOptions",
    "Converter",
    "MdtyPlugin",
    "PluginInfo",
    "RenderBlock",
    "ResolveSyntax",
    "SimplePlugin",
    "Syntax",
    "SyntaxKind",
]
