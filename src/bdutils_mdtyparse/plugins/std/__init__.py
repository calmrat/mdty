"""The standard plugins — everything the reference implementation ships.

Order matters when the registry loads them, and it encodes the dependency
graph between packs:

1. ``theme`` — provides the resources (themes, icons, emoji, layouts) the
   renderers resolve, and ``avatars`` the avatar providers/kinds beside them;
2. ``data`` — the generic serializations (json, csv);
3. ``html``, ``markdown``, ``charts``, ``web``, ``reveal`` — the targets and
   the component blocks they render;
4. ``documents`` — declares the document syntaxes (txt/pdf/docx/xlsx) other
   tools convert;
5. nothing else — a pack that adds *targets* only (docsparse's ``pdf``/``docx``/``xlsx``) is a plugin like any
   other and arrives through the entry-point group ``bdutils_mdtyparse.plugins``.

The registry itself knows nothing about this list: it is handed plugins
through the same API a third party uses, and :func:`~.registry.default_registry`
is the only place that decides to load all of them.
"""

from ...protocol import Support
from ..base import MdtyPlugin
from ..core import PLUGIN as CORE_PLUGIN
from .avatars import PLUGIN as AVATARS_PLUGIN
from .charts import PLUGIN as CHARTS_PLUGIN
from .data import PLUGIN as DATA_PLUGIN
from .documents import PLUGIN as DOCUMENTS_PLUGIN
from .markdown import PLUGIN as MARKDOWN_PLUGIN
from .reveal import PLUGIN as REVEAL_PLUGIN
from .theme import PLUGIN as THEME_PLUGIN
from .web import PLUGIN as WEB_PLUGIN

#: The plugins every build has: the protocol minimum plus the standard packs.
STD_PLUGINS: tuple[MdtyPlugin, ...] = (
    CORE_PLUGIN,
    THEME_PLUGIN,
    AVATARS_PLUGIN,
    DATA_PLUGIN,
    MARKDOWN_PLUGIN,
    WEB_PLUGIN,
    CHARTS_PLUGIN,
    REVEAL_PLUGIN,
    DOCUMENTS_PLUGIN,
)


def standard_plugins() -> tuple[MdtyPlugin, ...]:
    """The standard set this build ships — nothing optional is decided here.

    A pack whose dependency is another package (docsparse's document targets) publishes itself through the
    entry-point group ``bdutils_mdtyparse.plugins`` and
    :meth:`~bdutils_mdtyparse.plugins.registry.PluginRegistry.load_entry_points` registers it, so mdtyparse
    keeps its small dependency set and never imports docsparse.
    """
    return STD_PLUGINS


__all__ = ["STD_PLUGINS", "Support", "standard_plugins"]
