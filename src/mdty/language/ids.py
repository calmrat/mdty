"""Stable ids — the anchors of sections, headings, figures and blocks (SPEC §2.7).

An id is what a preview, an outline and a link point at, so it must survive edits that do not
touch the thing it names. Three rules make that true without id soup in the text:

* a **section**'s id is the slug of its name, or the ``anchor:`` key of its metadata when it has one
  (``id:`` is not used: in the document's first metadata it is the document's own identity, §5.3);
* a prose **heading**'s id is the slug of its title, or its trailing ``{#id}`` when it has one;
* a **figure**'s or **block**'s id is its explicit ``{#id}`` / ``id`` property, and it has none
  otherwise (a paragraph has no id at all — its identity is its content hash).

All ids of a document share one namespace (they are HTML anchors). Explicit ids win: they are
reserved first, and a derived id that collides with anything takes the first free ``-2``, ``-3``…
suffix, in document order, so assignment is deterministic. An explicit id that is not
``[a-z][a-z0-9-]*`` or is used twice is reported, never silently rewritten.

:func:`assign_ids` writes the result into the document (``Dataset.id``, ``ProseNode.id``) and
returns the findings; the parser calls it once, a document built in memory can call it too.
"""

import re

from bdutils_identityzero.normalize import slug_key

from ..codes import Code, Severity
from .issue import Issue
from .models import Dataset, Document
from .prose import ProseKind

#: The grammar of an id (an HTML anchor that is also a legal CSS identifier start).
ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")

#: What a name that slugs to nothing falls back to (``日本語`` has no ASCII slug).
SECTION_FALLBACK = "section"
HEADING_FALLBACK = "heading"

#: The metadata key of a section's explicit id, and the block property that carries a block's.
ANCHOR_KEY = "anchor"
ID_KEY = "id"


def slugify(text: str, fallback: str) -> str:
    """The id a *text* derives: its slug, or *fallback* when nothing of it survives."""
    return slug_key(text) or fallback


def assign_ids(document: Document) -> list[Issue]:
    """Fill every section, heading and figure id of *document*; return the findings.

    Findings are ``mdty.id.invalid`` (an explicit id outside the grammar) and ``mdty.id.duplicate``
    (an explicit id used twice) — both errors, both positioned at the line that declared it.
    """
    issues: list[Issue] = []
    taken: set[str] = set()

    def reserve(value: str, section: Dataset | None, line: int, what: str) -> None:
        if not ID_RE.match(value):
            issues.append(
                _finding(Code.ID_INVALID, f"{what} id {value!r} is not [a-z][a-z0-9-]*", section, line)
            )
        if value in taken:
            issues.append(_finding(Code.ID_DUPLICATE, f"{what} id {value!r} is used twice", section, line))
        taken.add(value)

    # Pass 1 — explicit ids are reserved first, whatever order they stand in.
    for section in document.datasets:
        explicit = _explicit_section_id(section)
        if explicit:
            reserve(explicit, section, _key_line(section), "section")
        for node in _nodes(section):
            if node.id:
                reserve(
                    node.id, section, node.line, "heading" if node.kind is ProseKind.HEADING else "figure"
                )
        for block in section.blocks:
            if block.properties.get(ID_KEY):
                reserve(
                    block.properties[ID_KEY], section, block.property_lines.get(ID_KEY, block.line), "block"
                )

    # Pass 2 — derived ids, in document order, take the first free suffix.
    def derive(base: str) -> str:
        candidate, counter = base, 1
        while candidate in taken:
            counter += 1
            candidate = f"{base}-{counter}"
        taken.add(candidate)
        return candidate

    for section in document.datasets:
        explicit = _explicit_section_id(section)
        section.id = explicit or derive(slugify(section.name, SECTION_FALLBACK))
        for node in _nodes(section):
            if node.kind is ProseKind.HEADING and not node.id:
                node.id = derive(slugify(node.title, HEADING_FALLBACK))
    return issues


def _explicit_section_id(section: Dataset) -> str:
    return section.metadata.extra.get(ANCHOR_KEY, "") if section.metadata is not None else ""


def _key_line(section: Dataset) -> int:
    meta = section.metadata
    return (meta.key_lines.get(ANCHOR_KEY) or meta.line or section.line) if meta is not None else section.line


def _nodes(section: Dataset):
    for prose in section.prose:
        yield from prose.nodes


def _finding(code: Code, message: str, section: Dataset | None, line: int) -> Issue:
    return Issue(
        Severity.ERROR,
        section.name if section is not None else None,
        None,
        None,
        message,
        line or None,
        None,
        code.value,
    )


__all__ = ["ANCHOR_KEY", "HEADING_FALLBACK", "ID_KEY", "ID_RE", "SECTION_FALLBACK", "assign_ids", "slugify"]
