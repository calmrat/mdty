"""The document layer's checks — what validation says about prose, ids, includes and reserved datasets.

``validate`` keeps the per-dataset checks of §14.4; everything the 1.1 document layer adds lives
here, so each concern is one small function with one code:

* the parser's own notes (an unclosed code fence, a fence that looks like a block nobody registered,
  a duplicate id) are re-emitted as findings, once;
* the document-level metadata keys (§5.3) are checked against their types;
* links in prose: a scheme allow-list, a length cap, anchors that exist, well-formed URNs and blob
  addresses, and the facts a fact link cites (§3.4); what a reader is *told* — link text and image alt
  text — is checked beside that (§14.4, LC-P5);
* heading order (§14.4, LC-P5): a level that skips a step, or a document that starts below ``#``;
* include fences are checked statically — reference grammar, the document's ``include_policy``
  (nothing is fetched, §15.1);
* the reserved ``mdty.*`` datasets keep their fixed columns, and unknown ``mdty.*`` names are errors;
* an untyped pipe table is prose, which is worth one informational line per section.
"""

import datetime as _dt
import re
from collections.abc import Collection, Iterator
from dataclasses import replace

from bdutils_corezero.web_vocabulary import DANGEROUS_URL_SCHEMES, SAFE_LINK_SCHEMES_WITH_TEL
from bdutils_identityzero import parse_entity_urn

from .codes import Code, Severity
from .language.issue import Issue
from .language.limits import ParseLimits
from .language.models import (
    INCLUDE_POLICIES,
    INCLUDE_POLICY_DENY,
    Dataset,
    DocMeta,
    Document,
    Include,
)
from .language.prose import ProseKind, ProseNode, iter_links
from .language.reserved import (
    FACT_URN_KIND,
    FACTS,
    MENTION_URN_KINDS,
    MENTIONS,
    RESERVED,
    URN_SCOPE,
    is_reserved_name,
)
from .language.writer import write_type
from .prose.text import WEAK_LINK_TEXTS, bare_target

#: Schemes any link may use.
STANDARD_SCHEMES = SAFE_LINK_SCHEMES_WITH_TEL
#: Schemes the platform's own stores answer (the host registers them, §3.4); a caller may pass its own set.
DEFAULT_HOST_SCHEMES = frozenset({"urn", "blob", "doc", "kb", "bundle"})
#: Schemes that execute or exfiltrate when followed: never links, always an error.
DANGEROUS_SCHEMES = DANGEROUS_URL_SCHEMES

#: ``blob:<sha256>`` — the content address of an asset.
_BLOB_RE = re.compile(r"^blob:[0-9a-f]{64}$")
_SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")
#: ``<scheme>:<opaque>[@<range>]`` — the shape of an include reference (§2.6).
_INCLUDE_REF_RE = re.compile(r"^[a-z][a-z0-9+.-]*:\S+$")
#: A BCP 47 tag, roughly: language, then subtags (``en``, ``pt-BR``, ``zh-Hant-TW``).
_LANG_RE = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
_ANCHOR_PREFIX = "#"


def check_document(
    document: Document,
    *,
    limits: ParseLimits,
    link_schemes: Collection[str] = DEFAULT_HOST_SCHEMES,
) -> list[Issue]:
    """Every document-layer finding of *document* (prose, ids, includes, reserved datasets, keys)."""
    issues: list[Issue] = list(document.parse_notes)
    issues.extend(_check_meta(document))
    issues.extend(_check_untyped_tables(document))
    issues.extend(_check_includes(document))
    issues.extend(_check_reserved(document))
    issues.extend(_check_links(document, limits, frozenset(link_schemes)))
    issues.extend(_check_link_text(document))
    issues.extend(_check_images(document))
    issues.extend(_check_headings(document))
    return issues


# ── document-level metadata (§5.3) ────────────────────────────────────────


def _check_meta(document: Document) -> Iterator[Issue]:
    meta = document.leading_metadata
    if meta is None:
        return
    first = document.datasets[0] if document.datasets else None
    extra = meta.extra

    def at(key: str) -> int | None:
        return meta.key_lines.get(key) or meta.line or None

    version = extra.get("kind_version")
    if version is not None and not version.isdigit():
        yield _finding(
            Severity.WARNING,
            Code.META_KIND_VERSION,
            f"metadata kind_version: {version!r} is not a non-negative integer",
            first,
            at("kind_version"),
        )
    policy = extra.get("include_policy")
    if policy is not None and policy not in INCLUDE_POLICIES:
        yield _finding(
            Severity.WARNING,
            Code.META_INCLUDE_POLICY,
            f"metadata include_policy: {policy!r} is not one of {INCLUDE_POLICIES}",
            first,
            at("include_policy"),
        )
    for key in ("created", "updated"):
        value = extra.get(key)
        if value is not None and not _is_iso8601(value):
            yield _finding(
                Severity.WARNING,
                Code.META_TIMESTAMP,
                f"metadata {key}: {value!r} is not an ISO 8601 date or datetime",
                first,
                at(key),
            )
    lang = extra.get("lang")
    if lang is not None and not _LANG_RE.match(lang):
        yield _finding(
            Severity.WARNING,
            Code.META_LANG,
            f"metadata lang: {lang!r} is not a BCP 47 language tag",
            first,
            at("lang"),
        )


def _is_iso8601(value: str) -> bool:
    try:
        _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            _dt.date.fromisoformat(value)
        except ValueError:
            return False
    return True


# ── untyped tables ────────────────────────────────────────────────────────


def _check_untyped_tables(document: Document) -> Iterator[Issue]:
    """One informational line per section whose pipe table is prose — a typo'd typed header looks the same."""
    for section in document.datasets:
        first = next(
            (node for prose in section.prose for node in prose.nodes if node.kind is ProseKind.TABLE), None
        )
        if first is not None:
            yield _finding(
                Severity.INFO,
                Code.TABLE_UNTYPED,
                "a pipe table without types is prose; give its header cells 'name: type' to make it data",
                section,
                first.line or None,
            )


# ── includes (§2.6) ───────────────────────────────────────────────────────


def _check_includes(document: Document) -> Iterator[Issue]:
    denied = document.meta.include_policy == INCLUDE_POLICY_DENY
    for section in document.datasets:
        for include in section.includes:
            if not _INCLUDE_REF_RE.match(include.ref):
                yield _finding(
                    Severity.ERROR,
                    Code.INCLUDE_REF,
                    f"include reference {include.ref!r} is not '<scheme>:<opaque>[@<range>]'",
                    section,
                    include.line or None,
                )
            if denied:
                yield _finding(
                    Severity.ERROR,
                    Code.INCLUDE_DENIED,
                    "this document declares include_policy: deny",
                    section,
                    include.line or None,
                )
            yield from _check_include_only(include, section)


def _check_include_only(include: Include, section: Dataset) -> Iterator[Issue]:
    if include.only and len(set(include.only)) != len(include.only):
        yield _finding(
            Severity.WARNING,
            Code.INCLUDE_REF,
            f"include only= lists a section twice: {', '.join(include.only)}",
            section,
            include.line or None,
        )


# ── reserved datasets (§5.4) ──────────────────────────────────────────────


def _check_reserved(document: Document) -> Iterator[Issue]:
    for section in document.datasets:
        if not is_reserved_name(section.name):
            continue
        schema = RESERVED.get(section.name)
        if schema is None:
            yield _finding(
                Severity.ERROR,
                Code.RESERVED_UNKNOWN,
                f"{section.name!r} is not a reserved dataset (known: {', '.join(sorted(RESERVED))})",
                section,
                section.line or None,
            )
            continue
        found = tuple(
            (column.name, write_type(replace(column.type_spec, annotations=()))) for column in section.columns
        )
        if found != schema.signature():
            yield _finding(
                Severity.ERROR,
                Code.RESERVED_COLUMNS,
                f"{section.name} must have the header {schema.header}",
                section,
                section.line or None,
            )
            continue
        yield from _check_urns(section)


def _check_urns(section: Dataset) -> Iterator[Issue]:
    """The ``urn`` column of facts and mentions must be a well-formed URN of the right kind."""
    if section.name not in (FACTS, MENTIONS):
        return
    kinds = (FACT_URN_KIND,) if section.name == FACTS else MENTION_URN_KINDS
    index = section.column_index("urn")
    if index is None:
        return
    for row_number, row in enumerate(section.rows):
        value = row[index]
        if isinstance(value, str) and not _is_platform_urn(value, kinds):
            line, col = section.cell_position(row_number, index) or (section.line, None)
            yield Issue(
                Severity.ERROR,
                section.name,
                "urn",
                row_number,
                f"{value!r} is not a urn:{URN_SCOPE}:<{'|'.join(kinds)}>:<id> URN",
                line or None,
                col,
                Code.LINK_URN.value,
            )


def _is_platform_urn(value: str, kinds: Collection[str]) -> bool:
    try:
        parts = parse_entity_urn(value)
    except ValueError:
        return False
    return parts.scope == URN_SCOPE and parts.kind in kinds


# ── links in prose (§3.4) ─────────────────────────────────────────────────


def _check_links(document: Document, limits: ParseLimits, host_schemes: frozenset[str]) -> Iterator[Issue]:
    anchors = _anchors(document)
    fact_rows = _fact_urns(document)
    for section, node in _prose_nodes(document):
        for link in iter_links(node):
            yield from _check_link(
                section, link.target, link.line, link.col, limits, host_schemes, anchors, fact_rows
            )


#: An alt text that names a file rather than the picture (``shot.png``, ``image 2.jpg``).
_ALT_FILENAME_RE = re.compile(r"^[\w .-]+\.(?:avif|bmp|gif|jpe?g|png|svg|webp)$", re.IGNORECASE)


def _check_link_text(document: Document) -> Iterator[Issue]:
    """What a link says (§14.4, LC-P5): no text at all, or a text that only repeats or gestures at the target."""
    for section, node in _prose_nodes(document):
        for link in iter_links(node):
            if link.image or link.autolink:
                continue  # images are the alt-text check's; an autolink's text IS its target, by definition
            text = link.text.strip()
            if not text:
                yield _finding(
                    Severity.WARNING,
                    Code.LINK_TEXT_MISSING,
                    "a link has no text: give it the words a reader follows",
                    section,
                    link.line or None,
                    link.col,
                )
            elif text.lower() in WEAK_LINK_TEXTS or _is_target_text(text, link.target):
                yield _finding(
                    Severity.INFO,
                    Code.LINK_TEXT_WEAK,
                    f"link text {text!r} says nothing about where it goes: name the destination",
                    section,
                    link.line or None,
                    link.col,
                )


def _is_target_text(text: str, target: str) -> bool:
    """Whether a link's text is its target (``https://x/y``, ``x/y`` or ``www.x/y``)."""
    return bool(bare_target(text)) and bare_target(text) == bare_target(target)


def _check_images(document: Document) -> Iterator[Issue]:
    """Image alt text (§14.4, LC-P5): a picture with no description, or one described by its file name."""
    for section, node in _prose_nodes(document):
        for link in iter_links(node):
            if not link.image:
                continue
            alt = link.text.strip()
            if not alt:
                yield _finding(
                    Severity.WARNING,
                    Code.FIGURE_ALT_MISSING,
                    f"image {link.target!r} has no alt text: say what it shows",
                    section,
                    link.line or None,
                    link.col,
                )
            elif _ALT_FILENAME_RE.match(alt):
                yield _finding(
                    Severity.WARNING,
                    Code.FIGURE_ALT_FILENAME,
                    f"image alt text {alt!r} is a file name: describe the picture instead",
                    section,
                    link.line or None,
                    link.col,
                )


def _headings(document: Document) -> Iterator[tuple[Dataset | None, int, int]]:
    """``(section, level, line)`` of every heading in document order.

    A section's own ``# Name`` is a level-1 heading; the prose headings inside it follow. The preamble's
    headings come first (``section`` is ``None`` there).
    """
    current: Dataset | None = None
    for section, node in _prose_nodes(document):
        if section is not current:
            current = section
            if section is not None:
                yield section, 1, section.line or 0
        if node.kind is ProseKind.HEADING:
            yield section, node.level or 1, node.line or 0


def _check_headings(document: Document) -> Iterator[Issue]:
    """Heading order (§14.4, LC-P5): a document that starts below ``#``, or a level that skips a step.

    A document whose title lives in metadata (``> title:``, §5.3) is not asked for a level-1 heading: the
    outline is judged from its first heading on.
    """
    titled = DocMeta.of(document.leading_metadata).title is not None
    previous = 1 if titled else 0
    for section, level, line in _headings(document):
        if previous == 0 and level > 1:
            yield _finding(
                Severity.WARNING,
                Code.HEADING_ORDER,
                f"the first heading is level {level}: a document starts with its title",
                section,
                line or None,
                1,
            )
        elif level > previous + 1:
            yield _finding(
                Severity.WARNING,
                Code.HEADING_ORDER,
                f"heading level {level} follows level {previous}: one step at a time keeps the outline",
                section,
                line or None,
                1,
            )
        previous = level


def _anchors(document: Document) -> set[str]:
    out = {section.id for section in document.datasets if section.id}
    for _, node in _prose_nodes(document):
        if node.id:
            out.add(node.id)
    for section in document.datasets:
        out.update(block.properties["id"] for block in section.blocks if block.properties.get("id"))
    return out


def _fact_urns(document: Document) -> set[str]:
    section = document.section(FACTS)
    index = section.column_index("urn") if section is not None else None
    if section is None or index is None:
        return set()
    return {value for row in section.rows if isinstance(value := row[index], str)}


def _prose_nodes(document: Document) -> Iterator[tuple[Dataset | None, ProseNode]]:
    for prose in document.preamble:
        for node in prose.nodes:
            yield None, node
    for section in document.datasets:
        for prose in section.prose:
            for node in prose.nodes:
                yield section, node


def _check_link(
    section: Dataset | None,
    target: str,
    line: int,
    col: int,
    limits: ParseLimits,
    host_schemes: frozenset[str],
    anchors: set[str],
    fact_rows: set[str],
) -> Iterator[Issue]:
    where = (line or None, col or None)

    def finding(severity: Severity, code: Code, message: str) -> Issue:
        return _finding(severity, code, message, section, where[0], where[1])

    if len(target) > limits.link_chars:
        yield finding(
            Severity.ERROR,
            Code.LINK_LENGTH,
            f"a link target of {len(target)} characters (limit {limits.link_chars})",
        )
        return
    if target.startswith(_ANCHOR_PREFIX):
        if target[len(_ANCHOR_PREFIX) :] not in anchors:
            yield finding(
                Severity.WARNING, Code.LINK_ANCHOR, f"no section, heading or figure has the id {target!r}"
            )
        return
    match = _SCHEME_RE.match(target)
    if match is None:
        return  # a relative reference: nothing to check
    scheme = match.group(1).lower()
    if scheme in DANGEROUS_SCHEMES:
        yield finding(
            Severity.ERROR, Code.LINK_SCHEME, f"the {scheme}: scheme is never a link: it renders as text"
        )
    elif scheme in STANDARD_SCHEMES:
        return
    elif scheme == "blob":
        if not _BLOB_RE.match(target):
            yield finding(
                Severity.ERROR, Code.LINK_BLOB, "a blob: reference is blob:<64 lowercase hex sha256>"
            )
    elif scheme == "urn":
        yield from _check_urn_link(target, fact_rows, finding)
    elif scheme not in host_schemes:
        yield finding(
            Severity.WARNING, Code.LINK_SCHEME, f"the {scheme}: scheme is not registered by the host"
        )


def _check_urn_link(target: str, fact_rows: set[str], finding) -> Iterator[Issue]:
    try:
        parts = parse_entity_urn(target)
    except ValueError:
        yield finding(Severity.ERROR, Code.LINK_URN, f"{target!r} is not a urn:<scope>:<kind>:<id> URN")
        return
    if parts.scope == URN_SCOPE and parts.kind == FACT_URN_KIND and target not in fact_rows:
        yield finding(Severity.WARNING, Code.FACTS_MISSING, f"{target!r} cites a fact with no row in {FACTS}")


# ── helpers ───────────────────────────────────────────────────────────────


def _finding(
    severity: Severity,
    code: Code,
    message: str,
    section: Dataset | None,
    line: int | None,
    col: int | None = None,
) -> Issue:
    return Issue(
        severity, section.name if section is not None else None, None, None, message, line, col, code.value
    )


__all__ = ["DANGEROUS_SCHEMES", "DEFAULT_HOST_SCHEMES", "STANDARD_SCHEMES", "check_document"]
