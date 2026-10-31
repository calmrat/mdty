"""The prose profile — the vocabulary a Markdown render reads, injected by the caller.

The prose engine never owns policy: link and image schemes, list bullets, the code-fence class and the
document wrapper are the fields of one frozen :class:`ProseProfile`. :func:`default_profile` is the
platform's copy defaults — the values docsparse's ``htmlkit`` shipped as ``markdown_policy.toml``
before the engine moved here (plan §43 MD-P2); the data file and its models are deleted, so the
numbers live in exactly one place.
"""

from dataclasses import dataclass

from bdutils_corezero.web_vocabulary import SAFE_LINK_SCHEMES_WITH_TEL

__all__ = [
    "ProseCode",
    "ProseDocument",
    "ProseImages",
    "ProseLinks",
    "ProseLists",
    "ProseProfile",
    "default_profile",
]


@dataclass(frozen=True, slots=True)
class ProseLinks:
    """Which link targets render as anchors, and how a bare URL's tail is trimmed."""

    schemes: frozenset[str]
    trailing_punctuation: str
    email_scheme: str


@dataclass(frozen=True, slots=True)
class ProseImages:
    """The schemes an image may keep when the render's :class:`~.context.ImageMode` is ``keep``."""

    schemes: frozenset[str]


@dataclass(frozen=True, slots=True)
class ProseLists:
    """The characters that open a bullet list item."""

    bullets: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ProseCode:
    """A fence info string matching ``language_pattern`` becomes ``<prefix><info>`` as a class."""

    language_pattern: str
    language_class_prefix: str


@dataclass(frozen=True, slots=True)
class ProseDocument:
    """The wrapper :func:`~.render.wrap_document` writes around a fragment."""

    doctype: str
    charset: str


@dataclass(frozen=True, slots=True)
class ProseProfile:
    """Everything a Markdown render needs to know that is policy rather than syntax."""

    version: int
    links: ProseLinks
    images: ProseImages
    lists: ProseLists
    code: ProseCode
    document: ProseDocument


#: The platform's copy defaults (docsparse's former ``markdown_policy.toml``).
DEFAULT_PROFILE = ProseProfile(
    version=1,
    links=ProseLinks(
        schemes=SAFE_LINK_SCHEMES_WITH_TEL,
        trailing_punctuation=".,:;!?*_~'\"",
        email_scheme="mailto",
    ),
    images=ProseImages(schemes=frozenset({"cid", "https"})),
    lists=ProseLists(bullets=("-", "*", "+", "\N{BULLET}")),
    code=ProseCode(language_pattern="^[A-Za-z0-9_+#.-]{1,32}$", language_class_prefix="language-"),
    document=ProseDocument(doctype="<!DOCTYPE html>", charset="utf-8"),
)


def default_profile() -> ProseProfile:
    """The shipped profile (:data:`DEFAULT_PROFILE`)."""
    return DEFAULT_PROFILE
