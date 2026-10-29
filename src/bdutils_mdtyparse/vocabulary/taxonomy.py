"""The concept index — every known concept, searchable and walkable.

A :class:`Taxonomy` is a registry of :class:`Concept`s keyed by dotted id.
Plugins *provide* concepts: the built-in packs live in
:mod:`bdutils_mdtyparse.vocabulary.catalog`, third-party plugins bring their
own (see :mod:`bdutils_mdtyparse.plugins`).  Registration records which
plugin provides each concept, so the index answers both "what is
``ui.check``?" and "who provides it?".
"""

from collections.abc import Iterator

from .concepts import Concept, ConceptStatus, check_concept_id


class Taxonomy:
    """An indexed collection of concepts, keyed by dotted id."""

    def __init__(self) -> None:
        self._concepts: dict[str, Concept] = {}
        self._providers: dict[str, str] = {}

    # ── Registration ────────────────────────────────────────────────────

    def add(self, concept: Concept, *, provider: str | None = None) -> None:
        """Register *concept*, optionally recording the providing plugin id.

        Raises :class:`ValueError` for a malformed or duplicate id — the
        taxonomy is an index, not a bag, and silent shadowing would make
        annotation semantics depend on load order.
        """
        problem = check_concept_id(concept.id)
        if problem is not None:
            raise ValueError(problem)
        if concept.id in self._concepts:
            raise ValueError(
                f"duplicate concept id {concept.id!r} "
                f"(already provided by {self._providers.get(concept.id, 'builtin')!r})"
            )
        self._concepts[concept.id] = concept
        if provider is not None:
            self._providers[concept.id] = provider

    def check(self) -> list[str]:
        """Return integrity problems (unresolvable parents / see-also links)."""
        problems: list[str] = []
        for concept in self._concepts.values():
            for parent in concept.parents:
                if parent not in self._concepts:
                    problems.append(f"{concept.id}: unknown parent {parent!r}")
            for ref in concept.see_also:
                if ref not in self._concepts:
                    problems.append(f"{concept.id}: unknown see-also reference {ref!r}")
        return problems

    # ── Lookup ──────────────────────────────────────────────────────────

    def get(self, concept_id: str) -> Concept | None:
        """Return the concept or ``None`` when it is unknown."""
        return self._concepts.get(concept_id)

    def provider(self, concept_id: str) -> str | None:
        """Return the plugin id that provides *concept_id*."""
        return self._providers.get(concept_id)

    def domains(self) -> tuple[str, ...]:
        """All domains present, sorted."""
        return tuple(sorted({c.domain for c in self._concepts.values()}))

    def roots(self, *, domain: str | None = None) -> list[Concept]:
        """Concepts with no parents (optionally within one domain)."""
        return sorted(
            (c for c in self._concepts.values() if not c.parents and (domain is None or c.domain == domain)),
            key=lambda c: c.id,
        )

    def children(self, concept_id: str) -> list[Concept]:
        """Direct children of *concept_id*, sorted by id."""
        return sorted(
            (c for c in self._concepts.values() if concept_id in c.parents),
            key=lambda c: c.id,
        )

    def search(
        self,
        term: str = "",
        *,
        domain: str | None = None,
        status: ConceptStatus | None = None,
    ) -> list[Concept]:
        """Find concepts by substring (id/title/summary), domain and/or status."""
        needle = term.strip().lower()
        found = [
            c
            for c in self._concepts.values()
            if (domain is None or c.domain == domain)
            and (status is None or c.status is status)
            and (
                not needle
                or needle in c.id.lower()
                or needle in c.title.lower()
                or needle in c.summary.lower()
            )
        ]
        return sorted(found, key=lambda c: c.id)

    def walk(self, *, domain: str | None = None) -> Iterator[tuple[int, Concept]]:
        """Depth-first walk as ``(depth, concept)`` pairs, sorted by id.

        A concept reachable through several parents is yielded once, at the
        depth of its first (alphabetically shallowest) path.
        """
        seen: set[str] = set()

        def _emit(concept: Concept, depth: int) -> Iterator[tuple[int, Concept]]:
            if concept.id in seen:
                return
            seen.add(concept.id)
            yield depth, concept
            for child in self.children(concept.id):
                yield from _emit(child, depth + 1)

        for root in self.roots(domain=domain):
            yield from _emit(root, 0)

    # ── Serialisation ───────────────────────────────────────────────────

    def to_jsonable(self) -> list[dict[str, object]]:
        """The full index as JSON-serialisable dicts (id-sorted, with providers)."""
        return [
            c.to_jsonable(provider=self._providers.get(c.id))
            for c in sorted(self._concepts.values(), key=lambda c: c.id)
        ]

    # ── Dunders ─────────────────────────────────────────────────────────

    def __len__(self) -> int:
        return len(self._concepts)

    def __iter__(self) -> Iterator[Concept]:
        return iter(sorted(self._concepts.values(), key=lambda c: c.id))

    def __contains__(self, concept_id: object) -> bool:
        return concept_id in self._concepts


__all__ = ["Taxonomy"]
