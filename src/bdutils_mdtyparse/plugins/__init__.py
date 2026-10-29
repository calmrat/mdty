"""Plugins — the extension SPI, and the minimal core pack.

The registry this package owns is the one ``mdty convert <file> --to <target>``
walks through, and it only knows the extension API:

* :mod:`bdutils_mdtyparse.plugins.base` — what a plugin *is*;
* :mod:`bdutils_mdtyparse.plugins.registry` — the index it is registered in;
* :mod:`bdutils_mdtyparse.plugins.core` — the protocol's own minimum (the
  ``mdty`` syntax, the canonical writer, the ``core.*`` vocabulary);
* :mod:`bdutils_mdtyparse.plugins.std` — the standard plugins the reference
  implementation ships (theme, data, markdown, web, charts, reveal,
  documents), assembled by ``standard_plugins()``;
* third-party plugins registered under the entry-point group
  ``bdutils_mdtyparse.plugins`` (an object satisfying
  :class:`~bdutils_mdtyparse.plugins.base.MdtyPlugin`).

Everything is a plugin: concepts, syntaxes (id + MIME + extensions + DSL),
blocks (components with a property DSL and renderers) and converters.
"""

from ..language.models import Document
from .base import (
    BlockRenderer,
    BlockType,
    Converter,
    ConvertOptions,
    MdtyPlugin,
    PluginInfo,
    RenderBlock,
    SimplePlugin,
    Syntax,
    SyntaxKind,
    ThemeResolver,
)
from .registry import ENTRY_POINT_GROUP, PluginRegistry, default_registry, reset_registry


def convert(document: Document, target: str, *, options: ConvertOptions | None = None) -> str | bytes:
    """Convert *document* to *target* using the default registry.

    Text, or bytes for a binary target (``pdf``/``docx``/``xlsx`` via a
    plugin another package publishes, §10.12).
    """
    return default_registry().convert(document, target, options=options)


__all__ = [
    "ENTRY_POINT_GROUP",
    "BlockRenderer",
    "BlockType",
    "ConvertOptions",
    "Converter",
    "MdtyPlugin",
    "PluginInfo",
    "PluginRegistry",
    "RenderBlock",
    "SimplePlugin",
    "Syntax",
    "SyntaxKind",
    "ThemeResolver",
    "convert",
    "default_registry",
    "reset_registry",
]
