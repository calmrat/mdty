"""Stable machine codes — what an :class:`~bdutils_mdtyparse.validate.Issue` is, independent of its wording.

A message is for a person and may be reworded; a **code** is for a program and never
changes meaning once published (SPEC §14.9). Codes are ``mdty.<area>.<name>``:
:class:`Code` is what ``validate`` and the document checks emit, :class:`SecurityCode`
what ``lint``'s source rules emit, :class:`Code.RENDER_FAILED` a render that could not
run — and the ``mdty.limit.<name>`` family is open-ended by construction, one member
per :class:`~bdutils_mdtyparse.language.limits.Limit`. The ``html.*`` codes belong to
docsparse's screen (``lint._SCREEN_SECURITY_CODES``), not to this package.

Every member is pinned by ``tests/test_codes.py``: each is documented in SPEC §14.9
and each ``validate`` finding carries one.
"""

from enum import StrEnum


class Severity(StrEnum):
    """How much a finding matters (§14.1): a false claim is an error, a gap is a warning, a hint is info."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class Code(StrEnum):
    """Every ``mdty.*`` finding the library can report, except the open ``mdty.limit.*`` family."""

    # ── parse (recover mode reports these instead of raising) ─────────────
    PARSE_SYNTAX = "mdty.parse.syntax"
    """A line the grammar cannot read (a malformed row, header, block body or template)."""
    PARSE_ROW_WIDTH = "mdty.parse.row_width"
    """A data row whose cell count differs from the header's."""
    PARSE_COMMENT = "mdty.parse.comment"
    """An unclosed ``<!--`` comment."""
    PARSE_FRONTMATTER = "mdty.parse.frontmatter"
    """An unclosed frontmatter block."""
    TYPE_SYNTAX = "mdty.type.syntax"
    """A type expression or cell literal that does not parse."""
    FENCE_UNCLOSED = "mdty.fence.unclosed"
    """A code fence with no closing fence (it runs to the end of the document)."""
    FENCE_UNREGISTERED_BLOCK = "mdty.fence.unregistered_block"
    """A fence whose info looks like a dotted block id nobody registered: a prose code block."""
    # ── template, dataset, metadata ──────────────────────────────────────
    TEMPLATE_MERGE = "mdty.template.merge"
    META_START = "mdty.meta.start"
    META_VALUE = "mdty.meta.value"
    META_FORMAT = "mdty.meta.format"
    META_VERSION = "mdty.meta.version"
    META_SCHEME = "mdty.meta.scheme"
    META_THEME = "mdty.meta.theme"
    META_LAYOUT = "mdty.meta.layout"
    META_KIND_VERSION = "mdty.meta.kind_version"
    # ── kinds (the declared shape of a document, plan §43 MD-P3) ──────────
    KIND_UNKNOWN = "mdty.kind.unknown"
    """The document declares a `kind` no registry knows (a newer producer, or a typo) — a warning, never a refusal."""
    KIND_VERSION_AHEAD = "mdty.kind.version_ahead"
    """The document's `kind_version` is newer than the registered kind's — a newer producer's shape."""
    KIND_MISSING_SECTION = "mdty.kind.missing_section"
    """A section the kind requires is absent."""
    KIND_BAD_SHAPE = "mdty.kind.bad_shape"
    """A declared section does not hold what the kind requires (a dataset, prose, an embed, a block)."""
    KIND_UNKNOWN_SECTION = "mdty.kind.unknown_section"
    """A section the kind declares no space for (only reported when the kind allows no extras)."""
    KIND_UNKNOWN_BLOCK = "mdty.kind.unknown_block"
    """A block whose type the section's declaration does not allow."""
    KIND_UNKNOWN_META = "mdty.kind.unknown_meta"
    """A metadata key the kind requires is missing (error) or one it does not declare is present (warning)."""
    KIND_COLUMN_MISMATCH = "mdty.kind.column_mismatch"
    """A dataset's columns are not the ones the kind declares for that section."""
    KIND_ROW_RANGE = "mdty.kind.row_range"
    """A dataset has fewer or more rows than the kind allows."""
    META_INCLUDE_POLICY = "mdty.meta.include_policy"
    META_TIMESTAMP = "mdty.meta.timestamp"
    META_LANG = "mdty.meta.lang"
    DATASET_DUPLICATE = "mdty.dataset.duplicate"
    DATASET_COUNT = "mdty.dataset.count"
    # ── extensions ───────────────────────────────────────────────────────
    ANNOTATION_CONCEPT = "mdty.annotation.concept"
    ANNOTATION_ARGUMENT = "mdty.annotation.argument"
    ANNOTATION_VALUE = "mdty.annotation.value"
    ANNOTATION_COLUMN = "mdty.annotation.column"
    ANNOTATION_REQUIRED = "mdty.annotation.required"
    ANNOTATION_VALUE_UNUSED = "mdty.annotation.value_unused"
    """A ``value=`` that occurs in no row of the column (and no declared enum): the label covers nothing."""
    BINDING_COLUMN_TYPE = "mdty.binding.column_type"
    """The column an annotation argument or block property names has a type its view cannot read (§10)."""
    BLOCK_TYPE = "mdty.block.type"
    BLOCK_PROPERTY = "mdty.block.property"
    BLOCK_VALUE = "mdty.block.value"
    BLOCK_COLUMN = "mdty.block.column"
    BLOCK_REQUIRED = "mdty.block.required"
    GLYPH_UNKNOWN = "mdty.glyph.unknown"
    COLOR_TOKEN = "mdty.color.token"
    LAYOUT_MODE = "mdty.layout.mode"
    LAYOUT_COLUMNS = "mdty.layout.columns"
    EMBED_SYNTAX = "mdty.embed.syntax"
    EMBED_DECODE = "mdty.embed.decode"
    # ── values ───────────────────────────────────────────────────────────
    CELL_EMPTY = "mdty.cell.empty"
    CELL_NULL = "mdty.cell.null"
    TYPE_ENUM = "mdty.type.enum"
    TYPE_RANGE = "mdty.type.range"
    TYPE_REGEX = "mdty.type.regex"
    REGEX_INVALID = "mdty.regex.invalid"
    REGEX_UNSAFE = "mdty.regex.unsafe"
    FK_TABLE = "mdty.fk.table"
    FK_COLUMN = "mdty.fk.column"
    FK_VALUE = "mdty.fk.value"
    # ── document layer ───────────────────────────────────────────────────
    ID_INVALID = "mdty.id.invalid"
    ID_DUPLICATE = "mdty.id.duplicate"
    LINK_SCHEME = "mdty.link.scheme"
    LINK_LENGTH = "mdty.link.length"
    LINK_ANCHOR = "mdty.link.anchor"
    LINK_URN = "mdty.link.urn"
    LINK_BLOB = "mdty.link.blob"
    LINK_TEXT_MISSING = "mdty.link.text_missing"
    """A link with no text at all (``[](url)``): nothing announces where it goes (§14.4, LC-P5)."""
    LINK_TEXT_WEAK = "mdty.link.text_weak"
    """A link whose text is the target itself or a generic phrase (``here``, ``read more``)."""
    HEADING_ORDER = "mdty.heading.order"
    """A heading level that skips a step (``##`` then ``####``), or a document starting below ``#``."""
    FIGURE_ALT_MISSING = "mdty.figure.alt_missing"
    """An image with no alt text: a reader who cannot see it gets nothing."""
    FIGURE_ALT_FILENAME = "mdty.figure.alt_filename"
    """An image whose alt text is a file name (``shot.png``): it names the file, not the picture."""
    RESERVED_UNKNOWN = "mdty.reserved.unknown"
    RESERVED_COLUMNS = "mdty.reserved.columns"
    FACTS_MISSING = "mdty.facts.missing"
    INCLUDE_REF = "mdty.include.ref"
    INCLUDE_DENIED = "mdty.include.denied"
    TABLE_UNTYPED = "mdty.table.untyped"
    """A pipe table with no types is prose (info): a typo'd typed header looks the same."""
    PROSE_RAW_HTML = "mdty.prose.raw_html"
    """Raw HTML in prose was escaped (the engine never passes markup through)."""
    PROSE_LINK_SCHEME = "mdty.prose.link_scheme"
    """A link or autolink target outside the profile's schemes rendered as its text."""
    PROSE_IMAGE_REFUSED = "mdty.prose.image_refused"
    """An image outside the profile's schemes rendered as its alt text."""
    PROSE_CONTROL_CHARS = "mdty.prose.control_chars"
    """Unrepresentable control characters were replaced (the engine's input cleaning)."""

    # ── the pipeline, not the document ────────────────────────────────────
    RENDER_FAILED = "mdty.render.failed"
    """The html render itself raised — there is no fragment to screen."""


class SecurityCode(StrEnum):
    """Every ``mdty.security.*`` finding ``lint``'s source rules and heuristics can report.

    A family of its own because these are read out of the *source text* before any renderer sees it
    (group ``safety`` in the shared checks manifest): a rule that disappears without its code disappearing
    fails ``tests/test_lint.py``'s binding test.
    """

    SCRIPT = "mdty.security.script"
    """A ``<script>`` construct in the source — an element whose content is executable."""
    RAW_HTML = "mdty.security.raw_html"
    """A raw HTML block element (``<iframe>``, ``<style>``, …) in the source."""
    JS_URL = "mdty.security.js_url"
    """A ``javascript:`` markdown link target — the script-in-a-link form."""
    DATA_URL = "mdty.security.data_url"
    """A ``data:text/html`` markdown link target — markup smuggled through a URL."""
    EVENT_HANDLER = "mdty.security.event_handler"
    """An inline ``on…=`` handler in free text (a warning: the escaped render is harmless)."""
    INLINE_EMBED = "mdty.security.inline_embed"
    """An ``embed(html)`` payload — inline markup a renderer is asked to trust."""
    REGEX_BACKTRACKING = "mdty.security.regex_backtracking"
    """A ``regex`` type spec with a catastrophic-backtracking shape (a review prompt, not a verdict)."""


#: The prefix of the open family: ``mdty.limit.rows_per_dataset`` and the rest.
LIMIT_CODE_PREFIX = "mdty.limit."

__all__ = ["LIMIT_CODE_PREFIX", "Code", "SecurityCode", "Severity"]
