"""Include expansion (§2.6, plan §43 MD-P3) — the one place a document's includes are fetched and spliced.

The parser *records* an include (``ref``, ``only``, ``as`` and the fence body's binds) and validation checks it
statically; nothing is fetched while parsing or validating.  :func:`expand` is the explicit fetch: it asks a
host-supplied :class:`Resolver` for each reference, splices the resolved document's sections in place of the
include, tags every spliced section with its origin (so a later finding names the included text, not the file it
was spliced into) and appends one ``imported`` row per include to ``mdty.provenance``.

A stored document therefore keeps its includes; a preview or an export expands first.  Everything that cannot
be done is an :class:`~bdutils_mdtyparse.exceptions.MdtyIncludeError`: an unknown reference, a cycle, a depth or
count past the limits, a section name the host already has (unless ``as`` names it), an ``only`` that names no
section of the resolved document.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from .exceptions import MdtyIncludeError
from .language.limits import TRUSTED_LIMITS, ParseLimits
from .language.models import Document
from .language.parser import parse_file
from .language.reserved import PROVENANCE, reserved_dataset

if TYPE_CHECKING:  # pragma: no cover - the models import only types; keep the module cycle-free
    from .language.models import Dataset, Include

__all__ = [
    "FILE_SCHEME",
    "FileResolver",
    "Resolver",
    "expand",
]

#: The scheme :class:`FileResolver` answers.
FILE_SCHEME = "file"


@runtime_checkable
class Resolver(Protocol):
    """The host's fetch of one include reference (SPEC §2.6) — the only thing `expand` cannot do itself.

    ``None`` means "not mine": the reference is unknown to this resolver, and expansion refuses it with a
    message naming the reference.  A resolver knows its own scheme (``bundle:``, ``doc:``, …); what it returns
    is a parsed document, already carrying whatever the platform stores.
    """

    def resolve(self, ref: str) -> Document | None: ...


class FileResolver:
    """A resolver over local files — ``file:<relative path>`` references under *root* (the CLI and tests).

    A version range on the reference is ignored (a directory of files has no versions); a path that is absolute
    or escapes *root* is refused, so an include can never read outside the tree it was given.
    """

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()

    def resolve(self, ref: str) -> Document | None:
        scheme, _, opaque = ref.partition(":")
        if scheme != FILE_SCHEME or not opaque:
            return None
        path = (self.root / opaque.split("@", 1)[0]).resolve()
        if not path.is_relative_to(self.root) or not path.is_file():
            return None
        return parse_file(path)


def expand(
    document: Document,
    resolver: Resolver,
    *,
    limits: ParseLimits | None = None,
    at: datetime | str | None = None,
    actor: str = "",
) -> Document:
    """*document* with every include replaced by what *resolver* returns for it — a new document, never a mutation.

    *at* is the timestamp the ``imported`` provenance rows carry (defaults to now, UTC); *actor* is who asked
    for the expansion — both are the host's to choose, and *at* is what makes a recorded expansion reproducible.
    """
    bounds = limits if limits is not None else TRUSTED_LIMITS
    stamp = at if at is not None else datetime.now(UTC)
    expanded = copy.deepcopy(document)
    state = _State(resolver=resolver, limits=bounds, at=stamp, actor=actor)
    state.run(expanded, depth=0, chain=(document.meta.id or "",))
    state.record(expanded)
    return expanded


class _State:
    """One expansion's bookkeeping: the limits a tree of includes is held to, and the rows it records."""

    def __init__(
        self,
        *,
        resolver: Resolver,
        limits: ParseLimits,
        at: datetime | str,
        actor: str,
    ) -> None:
        self.resolver = resolver
        self.limits = limits
        self.at = at
        self.actor = actor
        self.includes = 0
        self.bytes = 0
        self.rows: list[list[object]] = []

    def run(self, document: Document, *, depth: int, chain: tuple[str, ...]) -> None:
        """Walk *document*'s sections in order, replacing each include fence with what it resolves to.

        A spliced section is not walked again: the include's own tree was expanded — and recorded — before it
        got here, so the provenance rows read in the order the documents were opened.
        """
        position = 0
        while position < len(document.datasets):
            section = document.datasets[position]
            position += 1
            for include in _includes(section):
                resolved = self._open(include, depth=depth, chain=chain)
                self.rows.append(self._row(include))
                self.run(resolved, depth=depth + 1, chain=(*chain, include.ref))
                sections = self._splice(include, resolved, host=document)
                _splice_preamble(section, include, resolved)
                _drop(section, include)
                for offset, spliced in enumerate(sections):
                    spliced.source_ref = include.ref
                    document.datasets.insert(position + offset, spliced)
                position += len(sections)
                self._merge_templates(document, resolved, include)

    def _merge_templates(self, document: Document, resolved: Document, include: Include) -> None:
        """The resolved document's templates become the host's — ``as`` prefixes them, a clash is refused."""
        for name, template in resolved.templates.items():
            label = f"{include.as_name}.{name}" if include.as_name else name
            if label in document.templates:
                msg = f"include {include.ref!r}: template {name!r} is already declared here"
                raise MdtyIncludeError(msg)
            document.templates[label] = template

    def _open(self, include: Include, *, depth: int, chain: tuple[str, ...]) -> Document:
        if depth >= self.limits.include_depth:
            msg = (
                f"include {include.ref!r}: nested deeper than {self.limits.include_depth} levels "
                f"({' → '.join((*chain, include.ref))})"
            )
            raise MdtyIncludeError(msg)
        if include.ref in chain:
            msg = f"include cycle: {' → '.join((*chain, include.ref))}"
            raise MdtyIncludeError(msg)
        self.includes += 1
        if self.includes > self.limits.includes:
            msg = f"include {include.ref!r}: more than {self.limits.includes} includes in one document"
            raise MdtyIncludeError(msg)
        resolved = self.resolver.resolve(include.ref)
        if resolved is None:
            msg = f"include {include.ref!r}: no resolver answers this reference"
            raise MdtyIncludeError(msg)
        self.bytes += len(_canonical(resolved).encode("utf-8"))
        if self.bytes > self.limits.expanded_bytes:
            msg = f"include {include.ref!r}: the included documents pass {self.limits.expanded_bytes} bytes"
            raise MdtyIncludeError(msg)
        return resolved

    def _splice(self, include: Include, resolved: Document, *, host: Document) -> list[Dataset]:
        wanted = [
            section for section in resolved.datasets if not include.only or section.name in include.only
        ]
        if include.only:
            named = {section.name for section in wanted}
            unknown = [name for name in include.only if name not in named]
            if unknown:
                msg = f"include {include.ref!r}: only= names no section: {', '.join(unknown)}"
                raise MdtyIncludeError(msg)
        for section in wanted:
            if include.as_name:
                section.name = include.as_name if len(wanted) == 1 else f"{include.as_name}.{section.name}"
            if any(other.name == section.name for other in host.datasets if other is not section):
                msg = (
                    f"include {include.ref!r}: section {section.name!r} is already declared here "
                    "— give the include an `as=Name`"
                )
                raise MdtyIncludeError(msg)
        return wanted

    def _row(self, include: Include) -> list[object]:
        binds = include.binds
        return [
            len(self.rows) + 1,
            binds.get("actor", self.actor) or "",
            "imported",
            _datetime_value(binds.get("at"), self.at),
            binds.get("source") or None,
            include.ref,
            binds.get("note") or "",
        ]

    def record(self, document: Document) -> None:
        """Append the rows of this expansion to ``mdty.provenance``, creating the section when it is absent."""
        if not self.rows:
            return
        section = document.section(PROVENANCE)
        if section is None:
            section = reserved_dataset(PROVENANCE)
            document.datasets.append(section)
        section.rows.extend(self.rows)


def _includes(section: Dataset) -> Iterable[Include]:
    """The include fences of *section*, in document order."""
    return list(section.includes)


def _splice_preamble(section: Dataset, include: Include, resolved: Document) -> None:
    """What the included document says *before* its first section takes the include fence's place.

    The included document's leading metadata block is dropped with it: an include brings content, never the
    other document's identity (`format`, `title`, `kind`, `id`) into the host's own metadata.
    """
    if resolved.leading_metadata is not None:
        for candidate in resolved.datasets:
            if candidate.metadata is resolved.leading_metadata:
                candidate.metadata = None
    if not resolved.preamble:
        return
    at = section.items.index(include)
    for offset, node in enumerate(copy.deepcopy(resolved.preamble)):
        section.items.insert(at + offset, node)


def _drop(section: Dataset, include: Include) -> None:
    """Remove the include item (its record is the provenance row now)."""
    section.items = [item for item in section.items if item is not include]


def _canonical(document: Document) -> str:
    from .language.writer import write_document

    return write_document(document)


def _datetime_value(bound: str | None, fallback: datetime | str) -> datetime | str:
    """The ``at`` cell: what the fence binds, else the caller's stamp."""
    return bound or fallback
