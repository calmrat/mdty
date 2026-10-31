"""Docs plugin — declares the document, diagram and binary syntaxes.

These syntaxes are *known* to the registry — id, MIME type, extensions, kind —
but no converter ships here: a syntax declaration is vocabulary, not
capability.  Whichever plugin brings a converter makes one usable (e.g. a
docsparse's plugin registering ``pdf``/``docx``/``xlsx`` converters).

They are also what makes embedded content *typed* (§10.5):
``embed(mermaid)``, ``embed(svg)``, ``embed(png, encoding=base64)`` resolve
their MIME type and their rendering here.

Declaring them first is what makes

    mdty convert report.mdty --to pdf

fail with a precise message — "syntax 'pdf' (application/pdf) is declared,
but no installed plugin converts to it" — instead of "unknown target".
"""

from bdutils_corezero.media_types import ImageMime

from ...protocol import Support
from ..base import PluginInfo, SimplePlugin, Syntax, SyntaxKind

PLUGIN = SimplePlugin(
    info=PluginInfo(
        id="mdty.docs",
        title="Document, diagram and binary syntaxes",
        summary="Declares txt/pdf/docx/xlsx, mermaid/js/svg, png/bin — targets and embeds resolve by name, MIME or extension.",
        support=Support("1.0"),
    ),
    syntaxes=(
        Syntax(
            "txt",
            "text/plain",
            SyntaxKind.TEXT,
            (".txt", ".text"),
            "Plain text — unstyled prose.",
            "unstyled text",
        ),
        Syntax(
            "pdf",
            "application/pdf",
            SyntaxKind.DOCUMENT,
            (".pdf",),
            "Portable Document Format — a paginated document.",
            "paginated document (produced by tools such as docsparse)",
        ),
        Syntax(
            "docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            SyntaxKind.DOCUMENT,
            (".docx",),
            "Office Open XML word-processing document.",
            "word-processing document (produced by tools such as docsparse)",
        ),
        Syntax(
            "xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            SyntaxKind.STRUCTURED,
            (".xlsx",),
            "Office Open XML spreadsheet.",
            "spreadsheet workbook (produced by tools such as docsparse)",
        ),
        Syntax(
            "mermaid",
            "text/x-mermaid",
            SyntaxKind.CODE,
            (".mmd", ".mermaid"),
            "Mermaid diagram source — embeddable as typed content.",
            "diagram DSL, e.g. 'graph TD; A-->B'",
        ),
        Syntax(
            "js",
            "text/javascript",
            SyntaxKind.CODE,
            (".js", ".mjs"),
            "JavaScript source — embeddable as typed content.",
            "ECMAScript source text",
        ),
        Syntax(
            "svg",
            ImageMime.SVG,
            SyntaxKind.IMAGE,
            (".svg",),
            "Scalable Vector Graphics — text XML.",
            "'<svg>…</svg>' markup",
        ),
        Syntax(
            "png",
            ImageMime.PNG,
            SyntaxKind.IMAGE,
            (".png",),
            "Portable Network Graphics — binary bytes.",
            "binary image; embed with encoding=base64",
        ),
        Syntax(
            "bin",
            "application/octet-stream",
            SyntaxKind.BINARY,
            (".bin",),
            "Arbitrary bytes.",
            "raw bytes; embed with encoding=base64 or encoding=hex",
        ),
    ),
)


__all__ = ["PLUGIN"]
