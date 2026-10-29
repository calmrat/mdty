"""Document kinds — the declared shape of a document (plan §43 MD-P3; SPEC §10.14).

A **kind** is data, not code: a frozen declaration of the metadata keys a document must carry, the sections it
must (or may) have, what each section holds, and the bounds on its rows.  The document says which kind it is
(``> kind: meeting``, ``> kind_version: 2``) and *validation* is generic — one data-driven pass, no per-kind
Python.  Kinds arrive like everything else: through a plugin (``SimplePlugin(kinds=…)``) or the entry-point group
``bdutils_mdtyparse.plugins``, so a consumer registers its own without touching this package.

Findings are the usual ``mdty.kind.*`` codes and the usual severities: a document that *claims* a shape and does
not meet it is an error (a false claim), a section the kind does not know is a warning (forward compatible), an
unknown kind id or a kind version from the future is a warning (a newer producer).  Nothing here mutates the
document: :func:`check_kind` reports.
"""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from .codes import Code, Severity
from .language.issue import Issue
from .language.lexer import split_row
from .language.types import parse_type_spec
from .vocabulary import Param

if TYPE_CHECKING:  # pragma: no cover - the models import only types; keep the module cycle-free
    from .language.models import Dataset, Document

__all__ = [
    "GENERIC_KIND_ID",
    "KIND_KEY",
    "KIND_VERSION_KEY",
    "OWNED_SECTIONS",
    "PLACEHOLDER",
    "DocumentKind",
    "SectionSpec",
    "Shape",
    "check_kind",
    "document_kind",
    "document_kind_version",
]

#: The metadata keys a document uses to name its kind and its version (SPEC §5).
KIND_KEY = "kind"
KIND_VERSION_KEY = "kind_version"

#: The id of the kind every build ships — the declaration a converted artifact makes when it has no shape of
#: its own (SPEC §10.14).
GENERIC_KIND_ID = "generic"

_KIND_ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")
"""A kind id is one lowercase kebab word (``meeting-record``) — the id a document writes after ``kind:``."""

#: What a metadata key's placeholder value is, per :class:`~bdutils_mdtyparse.vocabulary.concepts.ParamKind`.
PLACEHOLDER: dict[str, str] = {
    "str": "text",
    "int": "0",
    "bool": "true",
    "enum": "",
    "column": "column",
    "any": "value",
}

#: Sections the engine owns: :func:`~bdutils_mdtyparse.includes.expand` writes ``mdty.provenance``, so no kind
#: declares it and no kind complains about it.
OWNED_SECTIONS = frozenset({"mdty.provenance"})


#: What a section may hold. ``DATASET``/``PROSE``/``EMBED``/``BLOCK`` name one thing; ``ANY`` accepts anything.
class Shape(StrEnum):
    """What a kind requires of a section's body."""

    DATASET = "dataset"
    PROSE = "prose"
    EMBED = "embed"
    BLOCK = "block"
    ANY = "any"


@dataclass(frozen=True, slots=True)
class SectionSpec:
    """One section a kind declares: its name (a glob), what it holds, and its bounds.

    ``header`` is the typed header text itself (``"| key: str | ordinal: int |"``) — the same spelling a document
    writes — so comparing a document's columns against a kind's is a string comparison of the *declaration*, and
    ``rows`` bounds the data rows (``(0, None)`` = any, ``(1, 3)`` = one to three).
    """

    name: str
    shape: Shape = Shape.DATASET
    required: bool = False
    header: str | None = None
    rows: tuple[int, int | None] = (0, None)
    blocks: tuple[str, ...] = ()
    extra_columns: bool = False

    def matches(self, section: str) -> bool:
        """Whether *section* is this spec's section — the name is a glob (``Content.*`` matches ``Content.hero``)."""
        return fnmatch.fnmatchcase(section, self.name)

    def rejection(self) -> str | None:
        """Why this declaration is unusable, or ``None`` — the checks a registry (or a plugin author) runs."""
        if not self.name.strip():
            return "empty section name"
        low, high = self.rows
        if low < 0:
            return f"rows floor {low} is negative"
        if high is not None and high < low:
            return f"rows ceiling {high} is below its floor {low}"
        if self.shape is not Shape.DATASET and self.header is not None:
            return f"a {self.shape.value} section declares no columns"
        if self.header is not None:
            try:
                _header_columns(self.header)
            except Exception as exc:  # the type grammar's own error is the reason, whatever it is
                return f"header does not parse as a typed header row ({exc})"
        return None


@dataclass(frozen=True, slots=True)
class DocumentKind:
    """A document's declared shape: its identity, its metadata keys, its sections and its version.

    ``upgrade`` is the one code hook: a callable that lifts an older ``kind_version`` to this one.  A reader
    calls it when it decides to; validation never does — validation reports, it does not rewrite.
    """

    id: str
    title: str
    version: int = 1
    summary: str = ""
    meta: tuple[Param, ...] = ()
    sections: tuple[SectionSpec, ...] = ()
    extra_sections: bool = False
    targets: tuple[str, ...] = ()
    themeable: bool = True
    includes: bool = True
    upgrade: Callable[[Document, int], Document] | None = field(default=None, compare=False, repr=False)

    def rejection(self) -> str | None:
        """Why this declaration is unusable, or ``None``."""
        if not _KIND_ID_RE.match(self.id):
            return f"invalid kind id {self.id!r} (lowercase kebab: a-z, 0-9, -)"
        if self.version < 1:
            return f"version {self.version} is below 1"
        for param in self.meta:
            if not param.name.strip():
                return "a metadata key has no name"
        seen: set[str] = set()
        for spec in self.sections:
            problem = spec.rejection()
            if problem is not None:
                return f"section {spec.name!r}: {problem}"
            if spec.name in seen:
                return f"section {spec.name!r} is declared twice"
            seen.add(spec.name)
        return None

    def section(self, name: str) -> SectionSpec | None:
        """The spec for *name*, exact match first, then the globs in declaration order."""
        exact = next((spec for spec in self.sections if spec.name == name), None)
        return exact or next((spec for spec in self.sections if spec.matches(name)), None)


def kind_skeleton(kind: DocumentKind) -> str:
    """The text a *kind*'s document starts from: its metadata block, its sections, its typed headers.

    A template for a human (``mdty kinds schema meeting``), not a document: a section the kind declares by
    glob is noted in a comment, prose is left empty, and a dataset gets its header and separator rows.
    """
    lines = [
        "> format: mdty",
        "> version: 1.1",
        f"> {KIND_KEY}: {kind.id}",
        f"> {KIND_VERSION_KEY}: {kind.version}",
    ]
    for param in kind.meta:
        if param.name in {KIND_KEY, KIND_VERSION_KEY}:
            continue
        value = param.default or (param.choices[0] if param.choices else PLACEHOLDER[param.kind.value])
        lines.append(f"> {param.name}: {value}")
    for spec in kind.sections:
        lines.append("")
        if "*" in spec.name:
            lines.append(f"<!-- {spec.name}: one or more sections, {spec.shape.value} -->")
            continue
        lines.append(f"# {spec.name}")
        if spec.shape is Shape.DATASET and spec.header:
            columns = _header_columns(spec.header)
            lines.append(spec.header)
            lines.append("| " + " | ".join(["---"] * len(columns)) + " |")
    return "\n".join(lines) + "\n"


def _header_columns(header: str) -> tuple[str, ...]:
    r"""The column names a typed header row declares (``"| key: str | ordinal: int |"`` → ``("key", "ordinal")``).

    The row is split by the format's own rule (:func:`~bdutils_mdtyparse.language.lexer.split_row`), never on every
    ``|``: a type may carry an escaped one — ``enum(x86\|arm)`` is how a union is spelled inside a table row (§4.2)
    — and a naive split cuts it in half and rejects a legitimate header.
    """
    text = header.strip()
    if not text.startswith("|"):
        text = f"| {text}"
    if not text.endswith("|"):
        text = f"{text} |"
    names: list[str] = []
    for cell in split_row(text):
        name, sep, spec = cell.partition(":")
        if not sep:
            msg = f"header cell {cell.strip()!r} is not 'name: type'"
            raise ValueError(msg)
        parse_type_spec(spec.strip())
        names.append(name.strip())
    return tuple(names)


def document_kind(document: Document) -> str | None:
    """The kind id the document declares in its metadata, if any."""
    metadata = document.leading_metadata
    if metadata is None:
        return None
    return (metadata.extra.get(KIND_KEY) or "").strip() or None


def document_kind_version(document: Document) -> int | None:
    """The declared ``kind_version``, when it is a non-negative integer (``document_checks`` reports the rest)."""
    metadata = document.leading_metadata
    raw = (metadata.extra.get(KIND_VERSION_KEY) or "").strip() if metadata is not None else ""
    return int(raw) if raw.isdigit() else None


def check_kind(document: Document, kind: DocumentKind, *, declared_version: int | None = None) -> list[Issue]:
    """Every finding that separates *document* from *kind* — one data-driven pass, no per-kind code.

    *declared_version* is the document's ``kind_version`` (read here when omitted); a version from the future is a
    warning, never an error: a newer producer's document must still load.
    """
    issues: list[Issue] = []
    metadata = document.leading_metadata
    sections = [section for section in document.datasets if section.name not in OWNED_SECTIONS]
    raw_version = (metadata.extra.get(KIND_VERSION_KEY) or "").strip() if metadata is not None else ""
    declared = int(raw_version) if raw_version.isdigit() else None
    if raw_version and declared is None:
        issues.append(
            _issue(
                Code.META_KIND_VERSION,
                Severity.WARNING,
                f"metadata {KIND_VERSION_KEY}: {raw_version!r} is not a non-negative integer — kept as written",
                line=_meta_line(document, KIND_VERSION_KEY),
            )
        )
    version = declared_version if declared_version is not None else declared
    if version is not None and version > kind.version:
        issues.append(
            _issue(
                Code.KIND_VERSION_AHEAD,
                Severity.WARNING,
                f"kind {kind.id!r} is version {kind.version}, this document declares {version}",
                line=_meta_line(document, KIND_VERSION_KEY),
            )
        )
    known = {param.name for param in kind.meta}
    for name in sorted(known):
        if not _has_meta(metadata, name):
            issues.append(
                _issue(
                    Code.KIND_UNKNOWN_META,
                    Severity.ERROR,
                    f"kind {kind.id!r} needs metadata {name!r}",
                    line=_meta_line(document),
                )
            )
    for key in _extra_keys(metadata):
        if key in {KIND_KEY, KIND_VERSION_KEY} or key in known:
            continue
        # A kind declares the metadata keys it owns; anything else is either this document's own note or a typo,
        # and only the latter matters — so this is a warning naming where to look.
        issues.append(
            _issue(
                Code.KIND_UNKNOWN_META,
                Severity.WARNING,
                f"kind {kind.id!r} declares no metadata key {key!r}",
                line=_meta_line(document, key),
            )
        )
    for spec in kind.sections:
        for section in (s for s in sections if spec.matches(s.name)):
            issues.extend(_check_section(section, spec, kind))
    if not kind.extra_sections:
        for section in sections:
            if kind.section(section.name) is None:
                issues.append(
                    _issue(
                        Code.KIND_UNKNOWN_SECTION,
                        Severity.WARNING,
                        f"kind {kind.id!r} declares no section {section.name!r}",
                        section=section,
                    )
                )
    for spec in kind.sections:
        if spec.required and not any(spec.matches(section.name) for section in sections):
            issues.append(
                _issue(
                    Code.KIND_MISSING_SECTION,
                    Severity.ERROR,
                    f"kind {kind.id!r} requires a section {spec.name!r}",
                    line=_meta_line(document),
                )
            )
    return issues


def _check_section(section: Dataset, spec: SectionSpec, kind: DocumentKind) -> list[Issue]:
    """One section against its spec: first what it holds, then its columns and row bounds."""
    what = {
        Shape.DATASET: ("a dataset (a typed table)", bool(section.columns)),
        Shape.PROSE: ("prose", bool(section.prose)),
        Shape.EMBED: ("an embed", bool(section.embeds)),
        Shape.BLOCK: ("a block", bool(section.blocks)),
    }.get(spec.shape)
    if what is not None and not what[1]:
        return [
            _issue(
                Code.KIND_BAD_SHAPE,
                Severity.ERROR,
                f"kind {kind.id!r} wants {spec.name!r} as {what[0]}",
                section=section,
            )
        ]
    issues: list[Issue] = []
    if spec.header is not None:
        wanted = _header_columns(spec.header)
        present = tuple(column.name for column in section.columns)
        if not spec.extra_columns and present != wanted:
            issues.append(
                _issue(
                    Code.KIND_COLUMN_MISMATCH,
                    Severity.ERROR,
                    f"kind {kind.id!r} declares {spec.name!r} as {' | '.join(wanted)}",
                    section=section,
                )
            )
        elif spec.extra_columns and not set(wanted) <= set(present):
            missing = ", ".join(name for name in wanted if name not in present)
            issues.append(
                _issue(
                    Code.KIND_COLUMN_MISMATCH,
                    Severity.ERROR,
                    f"kind {kind.id!r} needs the columns {missing} in {spec.name!r}",
                    section=section,
                )
            )
    for block in section.blocks:
        if spec.blocks and block.type not in spec.blocks:
            issues.append(
                _issue(
                    Code.KIND_UNKNOWN_BLOCK,
                    Severity.ERROR,
                    f"kind {kind.id!r} allows {', '.join(spec.blocks)} in {spec.name!r}, not {block.type!r}",
                    section=section,
                )
            )
    low, high = spec.rows
    rows = len(section.rows)
    if section.columns and (rows < low or (high is not None and rows > high)):
        ceiling = "" if high is None else f"..{high}"
        issues.append(
            _issue(
                Code.KIND_ROW_RANGE,
                Severity.ERROR,
                f"kind {kind.id!r} wants {low}{ceiling} rows in {spec.name!r}, found {rows}",
                section=section,
            )
        )
    return issues


def _has_meta(metadata: object, name: str) -> bool:
    """Whether the document carries metadata *name* (a declared field or an extra key)."""
    if metadata is None:
        return False
    if getattr(metadata, name, None) is not None:
        return True
    return bool(getattr(metadata, "extra", {}).get(name))


def _extra_keys(metadata: object) -> tuple[str, ...]:
    """Every free-form metadata key the document carries (``extra``, excluding the kind's own)."""
    return tuple(sorted(getattr(metadata, "extra", {}) or {}))


def _meta_line(document: Document, key: str | None = None) -> int | None:
    """The line of metadata *key* (or of the block) — where a document-level kind finding sits."""
    metadata = document.leading_metadata
    if metadata is None:
        return None
    return metadata.key_lines.get(key or "", None) or metadata.line or None


def _issue(
    code: Code,
    severity: Severity,
    message: str,
    *,
    section: Dataset | None = None,
    line: int | None = None,
) -> Issue:
    """A kind finding, positioned at *section*'s heading or at an explicit *line*."""
    where = section.name if section is not None else None
    at = section.line if section is not None else line
    source = section.source_ref if section is not None else None
    return Issue(severity.value, where, None, None, message, at, None, code.value, source=source)
