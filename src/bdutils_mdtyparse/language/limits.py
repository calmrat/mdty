"""Parse and render limits — every bound a document is held to, named in one place.

A document is data from somewhere: an editor box, an upload, a connector. Every
size, depth and count the library allocates for is therefore bounded by a field of
:class:`ParseLimits`, never by a literal at the point of use. Two presets ship:

* :data:`TRUSTED_LIMITS` — the CLI and in-process callers reading their own files
  (generous, but finite: a nesting bomb is still refused, not a ``RecursionError``);
* :data:`UNTRUSTED_LIMITS` — the profile every service that takes a document from a
  user uses (SPEC §15.2).

A caller that needs different numbers builds its own with ``dataclasses.replace``. A
check is one call, ``limits.check(Limit.ROWS_PER_DATASET, count, line=…)``, which raises
:class:`~bdutils_mdtyparse.exceptions.LimitError` — a typed, located error with the stable
code ``mdty.limit.<name>`` — the first moment the count is known to exceed the bound, so
nothing past the bound is allocated. Recover mode turns that error into an issue and
stops reading.

Reserved for later phases (declared so the contract is stable, enforced when the feature
lands): ``includes``/``include_depth``/``expanded_bytes`` — include expansion.
"""

from dataclasses import dataclass, fields
from enum import StrEnum

from ..exceptions import LimitError

KIB = 1024
MIB = 1024 * KIB


class Limit(StrEnum):
    """The name of one bound — equals the :class:`ParseLimits` field and the ``mdty.limit.<name>`` code."""

    SOURCE_BYTES = "source_bytes"
    LINES = "lines"
    LINE_CHARS = "line_chars"
    DATASETS = "datasets"
    COLUMNS = "columns"
    ROWS_PER_DATASET = "rows_per_dataset"
    CELLS = "cells"
    CELL_CHARS = "cell_chars"
    NESTING_DEPTH = "nesting_depth"
    EMBED_BYTES = "embed_bytes"
    EMBED_RATIO = "embed_ratio"
    PROSE_NODES = "prose_nodes"
    LIST_DEPTH = "list_depth"
    BLOCK_CHARS = "block_chars"
    TABLE_CELLS = "table_cells"
    OPS = "ops"
    INCLUDES = "includes"
    INCLUDE_DEPTH = "include_depth"
    EXPANDED_BYTES = "expanded_bytes"
    LINK_CHARS = "link_chars"
    REGEX_PATTERN = "regex_pattern"
    REGEX_SUBJECT = "regex_subject"
    RENDER_BYTES = "render_bytes"
    IMAGES = "images"
    IMAGE_BYTES = "image_bytes"


@dataclass(frozen=True, slots=True)
class ParseLimits:
    """Every bound in force while a document is parsed, validated and rendered."""

    source_bytes: int
    """UTF-8 size of the whole source."""
    lines: int
    line_chars: int
    """Characters on one source line (a table row is one line unless a cell spans lines)."""
    datasets: int
    """Sections (``# Name``) per document."""
    columns: int
    """Columns per table (and fields per inline object)."""
    rows_per_dataset: int
    cells: int
    """Cells per document, header cells excluded."""
    cell_chars: int
    nesting_depth: int
    """Depth of inline objects, arrays and JSON values inside a type or a cell."""
    embed_bytes: int
    """Decoded size of one embed payload, checked while decompressing."""
    embed_ratio: int
    """Largest decoded-to-encoded ratio a compressed embed may have..."""
    embed_ratio_free_bytes: int
    """...once it decodes past this many bytes: a small, highly repetitive payload is not a bomb."""
    prose_nodes: int
    list_depth: int
    """Nesting of list items and quotes in prose."""
    block_chars: int
    """Inline source of one prose block — a paragraph, heading or table cell."""
    table_cells: int
    """Cells of one prose table (the *per-document* bound is :attr:`cells`)."""
    ops: int
    """Work budget of one parse or render pass: a counter every loop ticks (pathological input)."""
    includes: int
    include_depth: int
    expanded_bytes: int
    link_chars: int
    regex_pattern: int
    """Characters of a ``[regex]`` constraint pattern."""
    regex_subject: int
    """Characters of a value a regex constraint is evaluated against."""
    regex_screen: bool
    """Refuse nested-quantifier patterns instead of running them (Python ``re`` cannot be interrupted)."""
    render_bytes: int
    images: int
    """Images inlined as data URIs per render."""
    image_bytes: int

    def check(self, limit: Limit, actual: int, *, line: int | None = None, column: int | None = None) -> None:
        """Raise :class:`LimitError` when *actual* exceeds the bound named *limit*."""
        maximum: int = getattr(self, limit.value)
        if actual > maximum:
            raise LimitError(limit.value, maximum, actual, line=line, column=column)

    def to_jsonable(self) -> dict[str, int | bool]:
        """Every bound by name (what a service publishes in its vocabulary)."""
        return {f.name: getattr(self, f.name) for f in fields(self)}


#: What the CLI and trusted in-process callers use: roomy, but every bound still finite.
TRUSTED_LIMITS = ParseLimits(
    source_bytes=64 * MIB,
    lines=2_000_000,
    line_chars=8 * MIB,
    datasets=10_000,
    columns=4_096,
    rows_per_dataset=1_000_000,
    cells=10_000_000,
    cell_chars=8 * MIB,
    nesting_depth=64,
    embed_bytes=64 * MIB,
    embed_ratio=1_000,
    embed_ratio_free_bytes=MIB,
    prose_nodes=1_000_000,
    list_depth=64,
    block_chars=512 * KIB,
    table_cells=100_000,
    ops=20_000_000,
    includes=256,
    include_depth=8,
    expanded_bytes=64 * MIB,
    link_chars=64 * KIB,
    regex_pattern=4_096,
    regex_subject=MIB,
    regex_screen=False,
    render_bytes=256 * MIB,
    images=4_096,
    image_bytes=64 * MIB,
)

#: The profile for a document that came from a user (SPEC §15.2; the plan's §11.1 table).
UNTRUSTED_LIMITS = ParseLimits(
    source_bytes=MIB,
    lines=50_000,
    line_chars=64 * KIB,
    datasets=200,
    columns=256,
    rows_per_dataset=20_000,
    cells=200_000,
    cell_chars=64 * KIB,
    nesting_depth=16,
    embed_bytes=4 * MIB,
    embed_ratio=50,
    embed_ratio_free_bytes=64 * KIB,
    prose_nodes=20_000,
    list_depth=8,
    block_chars=32 * KIB,
    table_cells=10_000,
    ops=1_000_000,
    includes=32,
    include_depth=4,
    expanded_bytes=4 * MIB,
    link_chars=2_048,
    regex_pattern=200,
    regex_subject=2_048,
    regex_screen=True,
    render_bytes=8 * MIB,
    images=64,
    image_bytes=512 * KIB,
)


def limits_for(*, untrusted: bool) -> ParseLimits:
    """The preset for a trust level."""
    return UNTRUSTED_LIMITS if untrusted else TRUSTED_LIMITS


__all__ = [
    "KIB",
    "MIB",
    "TRUSTED_LIMITS",
    "UNTRUSTED_LIMITS",
    "Limit",
    "LimitError",
    "ParseLimits",
    "limits_for",
]
