"""Small text helpers shared by the converters: input cleaning, URL scheme extraction, and the link-text
vocabulary two producers judge link text by (mdtyparse's document checks and docsparse's HTML screen), so the
two agree on what "the text is just the target" and "the text says nothing" mean."""

import re
import unicodedata

#: Characters XML (and so lxml) refuses, plus lone surrogates: replaced, never passed on.
_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff" + chr(0xFFFE) + chr(0xFFFF) + "]")
_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")
REPLACEMENT = "\N{REPLACEMENT CHARACTER}"
#: A byte-order mark at the start of an input is dropped.
BOM = "\N{ZERO WIDTH NO-BREAK SPACE}"

#: Link texts that say nothing about where they go (the word, not the destination) — WCAG 2.4.4 in one set.
WEAK_LINK_TEXTS = frozenset({"here", "click here", "read more", "more", "link", "this", "details", "website"})
_BARE_PREFIX = re.compile(r"^(?:https?://)?(?:www\.)?", re.IGNORECASE)


def clean_text(text: str) -> tuple[str, int]:
    """``text`` with unrepresentable characters replaced by U+FFFD, and how many were replaced."""
    cleaned, count = _ILLEGAL.subn(REPLACEMENT, text)
    return cleaned, count


def url_scheme(value: str) -> str | None:
    """Lower-case scheme of a URL, or ``None`` for a relative / scheme-less value.

    Whitespace, control and invisible format characters are removed first (a browser ignores tab and newline
    inside a scheme, so ``java\\tscript:`` is ``javascript:``), which makes the check an over-approximation.
    """
    squeezed = "".join(
        ch for ch in value if not ch.isspace() and unicodedata.category(ch) not in {"Cc", "Cf"}
    )
    match = _SCHEME.match(squeezed)
    return match.group(1).lower() if match else None


def bare_target(value: str) -> str:
    """A URL with its scheme, ``www.`` and trailing slash removed, lower-cased — for comparing link TEXT to a target.

    ``https://Example.org/a/`` and ``Example.org/a`` are the same destination, so a link whose text is either is
    judged the same way.
    """
    return _BARE_PREFIX.sub("", value.strip().rstrip("/")).lower()
