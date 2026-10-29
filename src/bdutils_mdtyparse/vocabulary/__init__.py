"""Concept taxonomy — the indexed vocabulary of everything the protocol knows.

Public entry points::

    from bdutils_mdtyparse.vocabulary import Concept, Taxonomy, default_taxonomy

    default_taxonomy().get("ui.check")      # Concept(id='ui.check', …)
    default_taxonomy().search("timeline")   # every timeline concept

Plugins extend the index: :func:`build_taxonomy` loads the built-in packs and
then every plugin's own concepts, recording which plugin provides each id.
"""

from collections.abc import Iterable

from .catalog import BUILTIN_CONCEPTS
from .concepts import ColumnRole, Concept, ConceptStatus, Param, ParamKind, check_concept_id
from .taxonomy import Taxonomy

#: Which built-in plugin provides each built-in domain's concepts.
BUILTIN_PROVIDERS: dict[str, str] = {
    "core": "mdty.core",
    "html": "mdty.web",
    "css": "mdty.web",
    "ui": "mdty.web",
    "ux": "mdty.web",
}


def load_builtin(taxonomy: Taxonomy) -> Taxonomy:
    """Register the built-in packs into *taxonomy* (with their providers)."""
    for concept in BUILTIN_CONCEPTS:
        taxonomy.add(concept, provider=BUILTIN_PROVIDERS.get(concept.domain))
    return taxonomy


def build_taxonomy(extra: Iterable[tuple[str, Concept]] = ()) -> Taxonomy:
    """Built-in packs plus ``(provider, concept)`` pairs from plugins."""
    taxonomy = load_builtin(Taxonomy())
    for provider, concept in extra:
        taxonomy.add(concept, provider=provider)
    return taxonomy


_DEFAULT: Taxonomy | None = None


def default_taxonomy() -> Taxonomy:
    """The built-in taxonomy, built once and shared (treat as read-only)."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = build_taxonomy()
    return _DEFAULT


__all__ = [
    "BUILTIN_PROVIDERS",
    "ColumnRole",
    "Concept",
    "ConceptStatus",
    "Param",
    "ParamKind",
    "Taxonomy",
    "build_taxonomy",
    "check_concept_id",
    "default_taxonomy",
    "load_builtin",
]
