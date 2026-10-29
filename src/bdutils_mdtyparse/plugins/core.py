"""The core plugin — the protocol's own minimum, and nothing else.

A document *is*: the ``core.*`` concept vocabulary, the ``mdty`` syntax, the
``generic`` kind every document can claim, and the canonical writer that
re-emits it.  That is the whole pack.  Everything
else the reference implementation ships — the ``json``/``csv`` serializations,
the ``md``/``html``/``reveal`` targets, charts, the theme and its resources,
the component blocks, the document syntax declarations — is a *plugin*
(:mod:`bdutils_mdtyparse.plugins.std`), or another package's published
plugin, registered through the same API a third party would use.

Keeping this module small is the point: if a change here is not about the
format itself, it belongs in a plugin.
"""

from ..kinds import GENERIC_KIND_ID, DocumentKind, SectionSpec, Shape
from ..language.writer import write_document
from ..protocol import Support
from ..vocabulary.catalog import CORE_CONCEPTS
from .base import PluginInfo, SimplePlugin, Syntax, SyntaxKind

#: The one kind this build ships (§10.14): a document that declares no shape of its own — a converted
#: artifact, an ad-hoc note.  It requires nothing and allows everything; naming it is what tells a consumer
#: that no owner-specific shape was declared.
GENERIC = DocumentKind(
    id=GENERIC_KIND_ID,
    title="Generic document",
    version=1,
    summary="Any document: sections hold a dataset, prose, blocks or embeds — nothing is required.",
    sections=(SectionSpec("*", Shape.ANY),),
    extra_sections=True,
)

PLUGIN = SimplePlugin(
    info=PluginInfo(
        id="mdty.core",
        title="Core",
        summary="The protocol's minimum: core.* concepts, the mdty syntax, the canonical writer.",
        support=Support("1.0"),
    ),
    concepts=CORE_CONCEPTS,
    syntaxes=(
        Syntax(
            "mdty",
            "application/x-mdty",
            SyntaxKind.MARKUP,
            (".mdty", ".mdtyped", ".tmd"),
            "Typed Markdown — typed tables with annotations and blocks.",
            "blockquote metadata + '# Dataset' + typed header rows + fenced blocks",
        ),
    ),
    converters={"mdty": write_document},
    kinds=(GENERIC,),
)

__all__ = ["GENERIC", "PLUGIN"]
