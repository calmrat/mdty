"""The prose engine — the Markdown a document keeps between its structure, rendered and inspected.

One implementation of the platform's CommonMark subset (moved from docsparse's ``htmlkit``, plan §43
MD-P2): :func:`to_html` renders a fragment, :func:`wrap_document` wraps one into a page, and the
element tree it builds (:mod:`~bdutils_mdtyparse.prose.dom`) plus the text helpers
(:mod:`~bdutils_mdtyparse.prose.text`) are what docsparse's CSS passes reuse — the dependency points
docsparse → mdtyparse, never back.

Policy is injected, never owned here: a :class:`~bdutils_mdtyparse.prose.profile.ProseProfile` carries
link/image schemes, list bullets, the fence class and the document wrapper; the bounds are the one
:class:`~bdutils_mdtyparse.language.limits.ParseLimits`. Findings are the one
:class:`~bdutils_mdtyparse.language.issue.Issue` with ``mdty.prose.*`` codes.
"""

from .context import ImageMode, ProseOptions, SoftBreak
from .dom import HEADINGS, VOID_TAGS, Attr, Element, Raw, Tag, element, serialize, tag_label, text_content
from .profile import ProseProfile, default_profile
from .render import ProseFragment, to_html, wrap_document

__all__ = [
    "HEADINGS",
    "VOID_TAGS",
    "Attr",
    "Element",
    "ImageMode",
    "ProseFragment",
    "ProseOptions",
    "ProseProfile",
    "Raw",
    "SoftBreak",
    "Tag",
    "default_profile",
    "element",
    "serialize",
    "tag_label",
    "text_content",
    "to_html",
    "wrap_document",
]
