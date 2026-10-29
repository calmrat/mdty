"""TMD document parser — text → :class:`Document`.

Parses a complete `.mdty` / `.mdtyped` / `.tmd` document into a :class:`Document`: an optional
preamble of prose, then ordered **sections** (:class:`Dataset`, one per ``# Name``), each holding
its typed table (if any) and, in document order, its prose, blocks, embeds and includes. The
parser is lenient about *constraints* (use :func:`~bdutils_mdtyparse.validate.validate` for
those) and strict about *syntax*:

* :func:`parse` / :func:`parse_file` raise on the first malformed line (§14.1);
* :func:`parse_document` is the **recovering** twin for editors: a bad row, header, fence or
  template becomes an :class:`~bdutils_mdtyparse.language.issue.Issue` and the rest still parses.

Everything between structure is **prose** and is kept, verbatim, in order (§2.5) — nothing a
reader wrote is dropped except comments (§7) and non-metadata frontmatter lines. Every bound a
document is held to is a :class:`~bdutils_mdtyparse.language.limits.ParseLimits` field, checked the
moment the count is known (strict: :class:`LimitError`; recover: an issue, then reading stops).

Format / version are always recognisable from the metadata blockquote or frontmatter — this is the
*deterministic file start* guarantee (§1). A document declaring ``version: 1.0`` keeps the 1.0
fence rule (:mod:`.fences`); every other document reads under the 1.1 rules.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ..codes import LIMIT_CODE_PREFIX, Code, Severity
from ..exceptions import LimitError, MdtyFileError, MdtyParseError, MdtyTypeError
from ..structure import resolve_block_ids
from .embeds import Embed
from .fences import (
    BLOCK_TYPE_RE,
    FenceKind,
    classify,
    looks_like_a_block_id,
    parse_block_body,
    parse_block_properties,
    parse_embed_info,
    parse_include_info,
)
from .ids import assign_ids
from .issue import Issue
from .lexer import (
    closes_code_fence,
    code_fence_open,
    count_line_breaks,
    fence_open,
    is_fence_close,
    is_separator_row,
    is_table_row,
    join_multiline_row,
    position_in,
    split_lines,
    split_row_spans,
    strip_body_comments,
    unescape,
)
from .limits import TRUSTED_LIMITS, Limit, ParseLimits
from .models import Block, Column, Dataset, Document, Include, Item, MergeNote, Metadata, Template
from .prose import Prose
from .templates import build_template, merge_annotations, parse_template_info, resolve_column
from .types import parse_type_spec
from .values import parse_cell

# ── Allowed metadata values (enum-constrained) ─────────────────────────────
FORMAT_VALUES = ("mdty", "mdtyped", "tmd")
#: Document versions this build reads. ``1.0`` keeps the 1.0 fence rule; ``1.1`` (and a missing
#: version) read under the document layer rules.
LEGACY_VERSIONS = ("1.0", "1.0.0")
SUPPORTED_VERSIONS = (*LEGACY_VERSIONS, "1.1", "1.1.0")

#: A leading byte-order mark is tolerated and ignored (§1.2).
BYTE_ORDER_MARK = "\ufeff"
#: The delimiter of a frontmatter block.
FRONTMATTER_MARK = "---"
#: The markers of the line kinds the parser tells apart before looking at anything else.
_COMMENT_LINE = "%%"
_HTML_COMMENT_OPEN = "<!--"
_HTML_COMMENT_CLOSE = "-->"
_SECTION_MARK = "# "
_NOT_A_SECTION_MARK = "## "
_QUOTE_MARK = "> "
_DESCRIPTION_MARK = "- "


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Parsed:
    """The outcome of :func:`parse_document`: a document that is as complete as it could be.

    ``issues`` are the errors the parser recovered from (and the limit that stopped it, if one
    did). The parser's *notes* — an unclosed code fence, a duplicate id — live in
    ``document.parse_notes`` and come out of :func:`~bdutils_mdtyparse.validate.validate` like any
    other finding, so ``[*parsed.issues, *validate(parsed.document)]`` reports each exactly once.
    """

    document: Document
    issues: tuple[Issue, ...] = field(default=())

    @property
    def ok(self) -> bool:
        """Whether the whole source parsed without a recovered error."""
        return not self.issues


def parse_file(
    path: str | Path, *, limits: ParseLimits | None = None, blocks: Collection[str] | None = None
) -> Document:
    """Parse a TMD file from disk.

    Raises :class:`MdtyFileError` if the file does not exist, cannot be read or is not valid
    UTF-8 (§1.2), :class:`LimitError` if it is larger than ``limits.source_bytes`` (checked before
    it is read) and :class:`MdtyParseError` on syntax errors.
    """
    return parse(_read(path, limits or TRUSTED_LIMITS), limits=limits, blocks=blocks)


def parse(text: str, *, limits: ParseLimits | None = None, blocks: Collection[str] | None = None) -> Document:
    """Parse a TMD document from a string.

    Handles both the blockquote-metadata form and the frontmatter form
    (``---`` / ``format: mdty`` / ``---``).  A leading byte-order mark is
    tolerated and ignored (§1.2); the rest of the document is untouched.

    *limits* bounds the work (default: :data:`~bdutils_mdtyparse.language.limits.TRUSTED_LIMITS`);
    *blocks* are the registered block ids that make a fence structure (default: the standard
    plugin registry's — see :mod:`bdutils_mdtyparse.structure`).
    """
    return _Parser(text, limits or TRUSTED_LIMITS, blocks, recover=False).run().document


def parse_document(
    text: str,
    *,
    limits: ParseLimits | None = None,
    blocks: Collection[str] | None = None,
    recover: bool = True,
) -> Parsed:
    """Parse *text* best-effort and report what went wrong instead of raising.

    With ``recover=True`` (the default) a malformed row, header, fence, template or metadata line
    becomes an issue and parsing continues after it; a bound from *limits* becomes a
    ``mdty.limit.*`` issue and reading stops there (what was read stays in the document, nothing
    past the bound is allocated). With ``recover=False`` this is :func:`parse` that returns its
    document in a :class:`Parsed`.
    """
    return _Parser(text, limits or TRUSTED_LIMITS, blocks, recover=recover).run()


def declared_version(lines: Sequence[str]) -> str | None:
    """The ``version`` the document's leading metadata declares, or ``None``.

    Reads the frontmatter block and the ``> `` lines before the first section — the only places
    the *deterministic file start* (§5.1) can be — without parsing anything else.
    """
    in_frontmatter = bool(lines) and lines[0].strip() == FRONTMATTER_MARK
    for index, raw in enumerate(lines):
        stripped = raw.strip()
        if in_frontmatter:
            if index and stripped == FRONTMATTER_MARK:
                in_frontmatter = False
                continue
            candidate = stripped
        elif stripped.startswith(_SECTION_MARK) and not stripped.startswith(_NOT_A_SECTION_MARK):
            return None
        elif stripped.startswith(_QUOTE_MARK):
            candidate = stripped[len(_QUOTE_MARK) :].strip()
        else:
            continue
        key, sep, value = candidate.partition(":")
        if sep and key.strip() == "version":
            return value.strip()
    return None


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def _read(path: str | Path, limits: ParseLimits) -> str:
    """The text of *path*: refused when too large (before reading), unreadable or not UTF-8."""
    p = Path(path)
    if not p.is_file():
        raise MdtyFileError(f"file not found: {p}")
    try:
        size = p.stat().st_size
        limits.check(Limit.SOURCE_BYTES, size)
        raw = p.read_bytes()
    except OSError as exc:
        raise MdtyFileError(f"cannot read {p}: {exc.strerror or exc}") from exc
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise MdtyFileError(f"{p} is not valid UTF-8 (at byte {exc.start})") from exc


# ---------------------------------------------------------------------------
# The parser
# ---------------------------------------------------------------------------


@dataclass
class _Run:
    """A run of prose lines not yet turned into a :class:`Prose`: ``(source line, text, in a code block)``."""

    lines: list[tuple[int, str, bool]] = field(default_factory=list)


class _Parser:
    """One parse of one text. Not reusable; :meth:`run` does everything."""

    def __init__(
        self, text: str, limits: ParseLimits, blocks: Collection[str] | None, *, recover: bool
    ) -> None:
        self.text = text
        self.limits = limits
        self._blocks_arg = blocks
        self._block_ids: frozenset[str] | None = None
        self.recover = recover
        self.issues: list[Issue] = []
        self.lines: list[str] = []
        self.legacy = False
        self.stopped = False
        # the document under construction
        self.datasets: list[Dataset] = []
        self.templates: dict[str, Template] = {}
        self.template_notes: list[MergeNote] = []
        self.notes: list[Issue] = []
        self.preamble: list[Prose] = []
        self.document_meta: Metadata | None = None
        # metadata waiting for the next section
        self.pending_meta: Metadata | None = None
        self.pending_lines: list[str] = []
        self.pending_numbers: list[int] = []
        self.pending_raw: list[str] = []
        # the section being read
        self.current: Dataset | None = None
        self.items: list[Item | _Run] = []
        self.open_run: _Run | None = None
        self.blank_lines: list[int] = []
        self.table_open = False
        self.awaiting_separator = False
        self.broken_table = False
        self.prose_pipe_line: int | None = None  # index of the last line taken as a prose table row
        self.last_line = 0
        # running totals for the document-wide limits
        self.nodes = 0
        self.cells = 0
        self.includes = 0

    # ── entry ──────────────────────────────────────────────────────────

    def run(self) -> Parsed:
        """Read everything; strict mode raises the first error, recover mode collects them."""
        try:
            self._prepare()
            self._loop()
            self._finish()
        except LimitError as exc:
            if not self.recover:
                raise
            self._record(exc, exc.line)
            self._finish_quietly()
        return Parsed(self._document(), tuple(self.issues))

    def _prepare(self) -> None:
        text = self.text.removeprefix(BYTE_ORDER_MARK)
        limits = self.limits
        # Characters never outnumber bytes, so a text longer than the byte bound is refused unmeasured.
        if len(text) > limits.source_bytes:
            raise LimitError(Limit.SOURCE_BYTES.value, limits.source_bytes, None)
        limits.check(Limit.SOURCE_BYTES, len(text.encode("utf-8")))
        limits.check(Limit.LINES, count_line_breaks(text) + 1)
        self.lines = split_lines(text)
        for number, line in enumerate(self.lines, start=1):
            limits.check(Limit.LINE_CHARS, len(line), line=number)
        self.legacy = declared_version(self.lines) in LEGACY_VERSIONS

    @property
    def block_ids(self) -> frozenset[str]:
        if self._block_ids is None:
            self._block_ids = resolve_block_ids(self._blocks_arg)
        return self._block_ids

    # ── the line loop ──────────────────────────────────────────────────

    def _loop(self) -> None:
        lines = self.lines
        n = len(lines)
        i = self._frontmatter()
        while i < n and not self.stopped:
            try:
                i = self._step(i)
            except LimitError as exc:
                if not self.recover:
                    exc.locate(i + 1)
                    raise
                self._record(exc, i + 1)
                self.stopped = True
            except (MdtyParseError, MdtyTypeError) as exc:
                if not self.recover:
                    # Whatever raised, the line being read is the best pointer the error has; a more
                    # precise position (a cell, a metadata line) was attached where it was known and wins.
                    exc.locate(i + 1)
                    raise
                self._record(exc, i + 1)
                i += 1  # a handler that fails has consumed nothing it did not report

    def _step(self, i: int) -> int:
        line = self.lines[i]
        stripped = line.strip()
        if not stripped:
            self.blank_lines.append(i + 1)
            return i + 1
        if stripped.startswith(_COMMENT_LINE):
            return i + 1  # a single-line comment (§7): to the end of the line, no effect on anything
        if stripped.startswith(_HTML_COMMENT_OPEN):
            return self._html_comment(i)
        if stripped.startswith(_QUOTE_MARK):
            return self._quote(i, line, stripped)
        if stripped.startswith(_SECTION_MARK) and not stripped.startswith(_NOT_A_SECTION_MARK):
            return self._section(i, stripped)
        opened = fence_open(stripped)
        if opened is not None:
            return self._fence(i, stripped, opened[0], opened[1])
        code = code_fence_open(stripped)
        if code is not None:  # a tilde fence: only ever prose code
            return self._code_fence(i, code[0], code[1])
        if is_table_row(stripped):
            return self._pipe(i, line, stripped)
        self._prose(i, line)
        return i + 1

    # ── frontmatter, comments, metadata ────────────────────────────────

    def _frontmatter(self) -> int:
        """Read the frontmatter block when the first line opens one; return the first line after it."""
        lines = self.lines
        if not lines or lines[0].strip() != FRONTMATTER_MARK:
            return 0
        close = next((j for j in range(1, len(lines)) if lines[j].strip() == FRONTMATTER_MARK), None)
        if close is None:
            exc = MdtyParseError(
                "unclosed frontmatter block (---)", line=1, code=Code.PARSE_FRONTMATTER.value
            )
            if not self.recover:
                raise exc
            self._record(exc, 1)
            return 0  # read the opener as ordinary text and carry on
        # Same parser as blockquote metadata: `key: value` lines plus `@concept(...)` annotation
        # lines; other YAML is ignored.
        relevant = [
            (number, text)
            for number, text in ((j + 1, lines[j].strip()) for j in range(1, close))
            if ":" in text or text.startswith("@")
        ]
        if relevant:
            self.pending_meta = self._metadata([t for _, t in relevant], [n for n, _ in relevant])
        return close + 1

    def _html_comment(self, i: int) -> int:
        """Skip a ``<!-- … -->`` comment, which may span lines; an unclosed one is an error (§7)."""
        lines = self.lines
        opened_at = i + 1
        j = i
        while j < len(lines) and _HTML_COMMENT_CLOSE not in lines[j]:
            j += 1
        if j >= len(lines):
            exc = MdtyParseError(
                f"unclosed '<!--' comment opened at line {opened_at}",
                line=opened_at,
                code=Code.PARSE_COMMENT.value,
            )
            if not self.recover:
                raise exc
            self._record(exc, opened_at)
            return len(lines)
        return j + 1

    def _quote(self, i: int, line: str, stripped: str) -> int:
        """A ``> `` line: a metadata line (for the next section) or, when it is neither, a quote in prose."""
        text = stripped[len(_QUOTE_MARK) :]
        if _is_metadata_line(text):
            self.pending_lines.append(text)
            self.pending_numbers.append(i + 1)
            self.pending_raw.append(line)
        else:
            self._prose(i, line)
        return i + 1

    def _flush_pending(self) -> None:
        """Parse accumulated blockquote lines into a :class:`Metadata`.

        A frontmatter block already parsed into ``pending_meta`` is *merged
        with*, not replaced by, the blockquote lines that follow it (§9.3):
        later keys win, and nothing the author wrote disappears.
        """
        if not self.pending_lines:
            return
        parsed = self._metadata(self.pending_lines, self.pending_numbers)
        if self.pending_meta is None:
            self.pending_meta = parsed
        else:
            _merge_metadata(self.pending_meta, parsed)
        self.pending_lines, self.pending_numbers, self.pending_raw = [], [], []

    def _metadata(self, lines: list[str], numbers: list[int]) -> Metadata:
        """Metadata of *lines*; in recover mode a malformed line is reported and left out, line by line."""
        try:
            return metadata_from_lines(lines, line_numbers=numbers)
        except MdtyParseError, MdtyTypeError:
            if not self.recover:
                raise
        # Some line is malformed: find which, line by line, so each is reported once and the rest is kept.
        merged = Metadata()
        for line, number in zip(lines, numbers, strict=True):
            try:
                _merge_metadata(merged, metadata_from_lines([line], line_numbers=[number]))
            except (MdtyParseError, MdtyTypeError) as exc:
                self._record(exc, number)
        return merged

    # ── sections ───────────────────────────────────────────────────────

    def _section(self, i: int, stripped: str) -> int:
        number = i + 1
        self._close_section()
        self._flush_pending()
        self.limits.check(Limit.DATASETS, len(self.datasets) + 1, line=number)
        if not self.datasets:
            self.document_meta = self.pending_meta
        name = stripped[len(_SECTION_MARK) :].strip()
        self.current = Dataset(name=name, metadata=self.pending_meta, line=number)
        self.pending_meta = None
        self.datasets.append(self.current)
        self.last_line = number
        self.table_open = self.awaiting_separator = self.broken_table = False
        return i + 1

    def _close_section(self) -> None:
        """Finish the section (or the preamble) being read: turn its pending prose into :class:`Prose`."""
        items = self._materialize(self.items)
        if self.current is None:
            self.preamble.extend(item for item in items if isinstance(item, Prose))
        else:
            self.current.items = items
            self.current.end_line = max(self.current.line, self.last_line)
        self.items = []
        self.open_run = None
        self.blank_lines = []
        self.prose_pipe_line = None

    def _materialize(self, items: list[Item | _Run]) -> list[Item]:
        out: list[Item] = []
        for item in items:
            if isinstance(item, _Run):
                prose = self._prose_of(item)
                if prose is not None:
                    out.append(prose)
            else:
                out.append(item)
        return out

    def _prose_of(self, run: _Run) -> Prose | None:
        if not any(text.strip() for _, text, _ in run.lines):
            return None
        prose = Prose.from_lines(
            [text for _, text, _ in run.lines],
            [number for number, _, _ in run.lines],
            limits=self.limits,
            used_nodes=self.nodes,
        )
        self.nodes += len(prose.nodes)
        return prose

    # ── prose ──────────────────────────────────────────────────────────

    def _prose(self, i: int, line: str, *, in_code: bool = False) -> None:
        """One line of prose; under the 1.0 rule a ``- `` line before the table is the description instead."""
        number = i + 1
        stripped = line.strip()
        if (
            self.legacy
            and self.current is not None
            and not self.current.columns
            and stripped.startswith(_DESCRIPTION_MARK)
        ):
            self.current.description.append(stripped[len(_DESCRIPTION_MARK) :].strip())
            return
        self.table_open = False
        self.broken_table = False
        if self.open_run is None:
            self.open_run = _Run()
            self.items.append(self.open_run)
        elif self.open_run.lines:
            # Blank lines between two lines of one run are content (they separate paragraphs).
            self.open_run.lines.extend((blank, "", False) for blank in self.blank_lines)
        self.blank_lines = []
        self.open_run.lines.append((number, line, in_code))
        self.last_line = number

    def _add_item(self, item: Item, last_line: int) -> None:
        """Append a structure item (block, embed, include): it ends the open prose run and the table."""
        self.open_run = None
        self.blank_lines = []
        self.table_open = False
        self.broken_table = False
        self.items.append(item)
        self.last_line = last_line

    # ── fences ─────────────────────────────────────────────────────────

    def _fence(self, i: int, stripped: str, fence: str, info: str) -> int:
        if not info and self.legacy:
            raise MdtyParseError(f"fence without a type at line {i + 1}: {stripped!r}")
        kind = classify(info, blocks=self.block_ids if not self.legacy else (), legacy=self.legacy)
        if kind is FenceKind.CODE:
            if looks_like_a_block_id(info):
                self._note(
                    Severity.INFO,
                    Code.FENCE_UNREGISTERED_BLOCK,
                    f"fence {info!r} looks like a block id but no plugin registers it: kept as a code block",
                    i + 1,
                )
            return self._code_fence(i, "`", len(fence))
        body_lines: list[str] = []
        j = i + 1
        size = 0
        while j < len(self.lines) and not is_fence_close(self.lines[j], fence):
            size += len(self.lines[j]) + 1
            self.limits.check(Limit.EMBED_BYTES, size, line=i + 1)
            body_lines.append(self.lines[j])
            j += 1
        if j >= len(self.lines):
            exc = MdtyParseError(
                f"unclosed content {info!r} — no closing fence", line=i + 1, code=Code.FENCE_UNCLOSED.value
            )
            if not self.recover:
                raise exc
            self._record(exc, i + 1)
            for k in range(
                i, len(self.lines)
            ):  # the rest of the text is what the fence swallowed: keep it as prose
                self._prose(k, self.lines[k], in_code=True)
            return len(self.lines)
        try:
            self._structure(kind, info, stripped, i, body_lines, j)
        except LimitError:
            raise
        except (MdtyParseError, MdtyTypeError) as exc:
            if not self.recover:
                raise
            self._record(exc, exc.line or i + 1)
            if kind is not FenceKind.TEMPLATE:
                for k in range(i, j + 1):  # keep what could not be read as text rather than dropping it
                    self._prose(k, self.lines[k], in_code=True)
        return j + 1

    def _structure(
        self, kind: FenceKind, info: str, stripped: str, i: int, body_lines: list[str], j: int
    ) -> None:
        number = i + 1
        body = "\n".join(body_lines)
        if kind is FenceKind.TEMPLATE:
            directive = parse_template_info(info)
            assert directive is not None  # classify() said template
            # Templates are document-scoped: they may stand before or after datasets, but only
            # before their first use (§10.6).
            if directive.name in self.templates:
                raise MdtyParseError(f"duplicate template {directive.name!r}")
            template, notes = build_template(
                directive, body_lines, self.templates, line=number, limits=self.limits
            )
            self.templates[directive.name] = template
            self.template_notes.extend(notes)
            return
        if self.current is None:
            raise MdtyParseError(f"fenced content before any dataset header: {stripped!r}")
        if kind is FenceKind.EMBED:
            spec = parse_embed_info(info)
            assert spec is not None  # classify() said embed
            # The body is raw payload: no property parsing, no comment stripping, no escaping.
            embed = Embed(
                syntax=spec.syntax,
                content=body,
                encoding=spec.encoding,
                compression=spec.compression,
                source="fence",
                line=number,
            )
            self.current.embeds.append(embed)
            self._add_item(embed, j + 1)
        elif kind is FenceKind.INCLUDE:
            ref, only, as_name = parse_include_info(info)
            self.includes += 1
            self.limits.check(Limit.INCLUDES, self.includes, line=number)
            binds, _ = parse_block_body(body_lines, "include", first_line=number + 1)
            self._add_item(Include(ref=ref, only=only, as_name=as_name, binds=binds, line=number), j + 1)
        else:
            if not BLOCK_TYPE_RE.match(info):
                raise MdtyParseError(f"block without a valid type at line {number}: {stripped!r}")
            properties, property_lines = parse_block_body(body_lines, info, first_line=number + 1)
            block = Block(
                type=info, properties=properties, body=body, line=number, property_lines=property_lines
            )
            self.current.blocks.append(block)
            self._add_item(block, j + 1)

    def _code_fence(self, i: int, char: str, length: int) -> int:
        """A prose code block: every line through its closing fence belongs to the text around it."""
        lines = self.lines
        j = i + 1
        while j < len(lines) and not closes_code_fence(lines[j], char, length):
            j += 1
        closed = j < len(lines)
        end = j if closed else len(lines) - 1
        if not closed:
            self._note(
                Severity.WARNING,
                Code.FENCE_UNCLOSED,
                "code fence has no closing fence: it runs to the end of the document",
                i + 1,
            )
        for k in range(i, end + 1):
            self._prose(k, lines[k], in_code=True)
        return end + 1

    # ── tables ─────────────────────────────────────────────────────────

    def _pipe(self, i: int, line: str, stripped: str) -> int:
        """A line that starts with ``|``: a typed table row, or — where it cannot be one — prose."""
        ds = self.current
        adjacent_prose_table = self.prose_pipe_line is not None and self.prose_pipe_line == i - 1
        if ds is None:
            # Data with no section to belong to is an error — a row that declares types certainly is
            # one; an untyped pipe table is prose (the preamble of a Markdown file).
            if self.legacy or (not adjacent_prose_table and ":" in stripped):
                raise MdtyParseError(f"table row before any dataset header: {stripped!r}")
            return self._prose_pipe(i, line)
        if self.broken_table:
            return i + 1  # the header of this table was reported; its rows are not data
        if not ds.columns:
            if adjacent_prose_table:
                return self._prose_pipe(i, line)
            if is_separator_row(stripped):
                if self.legacy:
                    return i + 1  # a stray separator is skipped under the 1.0 rule
                return self._prose_pipe(i, line)
            if not self.legacy and not self._header_is_typed(stripped):
                return self._prose_pipe(i, line)
            return self._header(i, line, stripped)
        # A table has started: rows continue it while nothing else has come in between; under the
        # 1.1 rule a pipe block after other content is an untyped table in prose.
        if not self.legacy and not self.table_open:
            return self._prose_pipe(i, line)
        return self._data_row(i, line, stripped)

    def _prose_pipe(self, i: int, line: str) -> int:
        self._prose(i, line)
        self.prose_pipe_line = i
        return i + 1

    def _header_is_typed(self, stripped: str) -> bool:
        """Whether a pipe row opens a *typed* table: a cell declares a type, or a template supplies them."""
        if ":" in stripped:
            return True
        meta = self.current.metadata if self.current is not None else None
        if meta is not None and meta.template:
            return True
        return any(text.partition(":")[0].strip() == "template" for text in self.pending_lines)

    def _header(self, i: int, line: str, stripped: str) -> int:
        ds = self.current
        assert ds is not None
        number = i + 1
        # Metadata blockquotes may appear before the header and/or between the header and the
        # table — both belong to this dataset, and a later blockquote fills/overrides the earlier
        # one (a silent drop here would lose `> template: …`).
        self._flush_pending()
        if self.pending_meta is not None:
            if ds.metadata is None:
                ds.metadata = self.pending_meta
                if len(self.datasets) == 1:
                    self.document_meta = self.pending_meta
            else:
                _merge_metadata(ds.metadata, self.pending_meta)
            self.pending_meta = None
        try:
            _apply_template(ds, self.templates)
            self.limits.check(Limit.COLUMNS, len(split_row_spans(line)), line=number)
            _parse_header(ds, line, number, self.templates, self.template_notes, self.limits)
        except LimitError:
            raise
        except (MdtyParseError, MdtyTypeError) as exc:
            if not self.recover:
                raise
            ds.columns = []
            self.broken_table = True
            self._record(exc, number)
            return i + 1
        self._extract_description(ds)
        ds.table_at = len(self.items)
        self.table_open = True
        self.awaiting_separator = True
        self.last_line = number
        return i + 1

    def _extract_description(self, ds: Dataset) -> None:
        """The table has started: the ``- `` lines before it are the section's description (§2.2).

        They were kept as prose lines until now because a section *without* a table keeps them as
        a list. Code-block lines are never taken. A blank line left doubled by a removal is closed up.
        """
        self.items = self._materialize_lead(ds, self.items)

    def _materialize_lead(self, ds: Dataset, items: list[Item | _Run]) -> list[Item | _Run]:
        lead: list[Item | _Run] = []
        for item in items:
            if isinstance(item, _Run):
                kept: list[tuple[int, str, bool]] = []
                removed_before = False
                for entry in item.lines:
                    _, text, in_code = entry
                    stripped = text.strip()
                    if not in_code and stripped.startswith(_DESCRIPTION_MARK):
                        ds.description.append(stripped[len(_DESCRIPTION_MARK) :].strip())
                        removed_before = True
                        continue
                    if removed_before and not stripped and kept and not kept[-1][1].strip():
                        continue  # do not leave a doubled blank line behind a removed bullet
                    removed_before = False
                    kept.append(entry)
                item = _Run(kept)
            lead.append(item)
        materialized = self._materialize(lead)
        self.open_run = None
        return list(materialized)

    def _data_row(self, i: int, line: str, stripped: str) -> int:
        ds = self.current
        assert ds is not None
        number = i + 1
        # A separator row is recognised in exactly one place: directly after the header row (§2).
        # Anywhere else a separator-shaped row is ordinary data — otherwise a data row of `---`
        # cells would vanish without a trace.
        if self.awaiting_separator and is_separator_row(stripped):
            self.awaiting_separator = False
            return i + 1
        self.awaiting_separator = False
        # Data row (may span multiple lines for backtick cells)
        consumed = 1
        try:
            row_text, consumed = join_multiline_row(self.lines, i, max_chars=self.limits.cell_chars)
            cells = split_row_spans(row_text)
            self.limits.check(Limit.ROWS_PER_DATASET, len(ds.rows) + 1, line=number)
            self.cells += len(cells)
            self.limits.check(Limit.CELLS, self.cells, line=number)
            if len(cells) != len(ds.columns):
                raise MdtyParseError(
                    f"dataset {ds.name!r}, row {len(ds.rows) + 1}: {len(cells)} cells, expected {len(ds.columns)}",
                    code=Code.PARSE_ROW_WIDTH.value,
                )
            row: list[object] = []
            positions: list[tuple[int, int]] = []
            for (raw_cell, offset), col in zip(cells, ds.columns, strict=True):
                where = (number, offset + 1) if consumed == 1 else position_in(row_text, offset, number)
                positions.append(where)
                self.limits.check(Limit.CELL_CHARS, len(raw_cell), line=where[0], column=where[1])
                try:
                    row.append(parse_cell(unescape(raw_cell), col.type_spec, limits=self.limits))
                except (MdtyTypeError, LimitError) as exc:
                    exc.locate(*where)
                    raise
        except LimitError:
            raise
        except (MdtyParseError, MdtyTypeError) as exc:
            if not self.recover:
                raise
            self._record(exc, number)
            return i + max(consumed, 1)
        ds.rows.append(row)
        ds.row_positions.append(positions)
        self.table_open = True
        self.last_line = i + consumed
        return i + consumed

    # ── findings ───────────────────────────────────────────────────────

    def _record(self, exc: MdtyParseError | MdtyTypeError, line: int | None) -> None:
        """Keep a recovered error as an issue (recover mode only)."""
        code = exc.code
        if isinstance(exc, LimitError) and not code.startswith(LIMIT_CODE_PREFIX):  # pragma: no cover
            code = f"{LIMIT_CODE_PREFIX}{exc.limit}"
        self.issues.append(
            Issue(
                Severity.ERROR,
                self.current.name if self.current is not None else None,
                None,
                None,
                str(exc),
                exc.line or line,
                exc.column,
                code,
            )
        )

    def _note(self, severity: Severity, code: Code, message: str, line: int) -> None:
        self.notes.append(
            Issue(
                severity,
                self.current.name if self.current is not None else None,
                None,
                None,
                message,
                line,
                None,
                code.value,
            )
        )

    # ── finishing ──────────────────────────────────────────────────────

    def _finish(self) -> None:
        # Metadata with no section after it. In a document with sections it is text at the end of the
        # last one; in a document with none it is the document's own metadata.
        if self.datasets:
            for number, raw in zip(self.pending_numbers, self.pending_raw, strict=True):
                self._prose(number - 1, raw)
            self.pending_lines, self.pending_numbers, self.pending_raw = [], [], []
        else:
            self._flush_pending()
            self.document_meta = self.pending_meta
            self.pending_meta = None
        self._close_section()

    def _finish_quietly(self) -> None:
        """After a limit stopped the read: close what is open without any further checks that could raise."""
        self.pending_lines, self.pending_numbers, self.pending_raw = [], [], []
        if not self.datasets:
            self.document_meta = self.pending_meta
        try:
            self._close_section()
        except LimitError:
            self.items = []
            self.open_run = None

    def _document(self) -> Document:
        document = Document(
            datasets=self.datasets,
            templates=self.templates,
            template_notes=self.template_notes,
            preamble=self.preamble,
            metadata=self.document_meta,
            parse_notes=self.notes,
        )
        document.parse_notes.extend(assign_ids(document))
        return document


# ---------------------------------------------------------------------------
# Internal
# ---------------------------------------------------------------------------


def _is_metadata_line(text: str) -> bool:
    """Whether the text after ``> `` is a metadata line: an annotation, a comment, or ``key: value`` (§5.2)."""
    body = text.strip()
    if not body or body.startswith(_COMMENT_LINE) or body.startswith("@"):
        return True
    key, sep, _ = body.partition(":")
    return bool(sep) and bool(key.strip())


def metadata_from_lines(lines: list[str], *, line_numbers: Sequence[int] | None = None) -> Metadata:
    """Parse metadata lines, reporting annotation syntax errors as parse errors.

    *line_numbers* are the 1-based source lines of *lines* (see
    :meth:`Metadata.from_lines`); the error keeps the position of the line it came from.
    """
    try:
        return Metadata.from_lines(lines, line_numbers=line_numbers)
    except MdtyTypeError as exc:
        raise MdtyParseError(str(exc), line=exc.line, column=exc.column) from exc


def _parse_header(
    dataset: Dataset,
    line: str,
    line_no: int,
    templates: dict[str, Template],
    notes: list[MergeNote],
    limits: ParseLimits,
) -> None:
    """Parse the header row into :class:`Column` objects.

    With a template attached (§10.6), a cell may be a **bare name** — the
    definition (type, modifiers, annotations, relationships) is inherited
    from the template — and a declared cell merges under the template's
    merge strategy.  *line_no* is the row's 1-based source line: each column
    records where its cell is, and an error is attached to the cell that
    caused it.
    """
    template: Template | None = None
    if dataset.metadata is not None and dataset.metadata.template:
        template = templates.get(dataset.metadata.template)
    cells = split_row_spans(line)
    first = len(dataset.columns)
    seen: set[str] = set()
    for raw, offset in cells:
        try:
            _parse_header_cell(dataset, raw, template, seen, notes, line_no, limits)
        except (MdtyParseError, MdtyTypeError) as exc:
            exc.locate(line_no, offset + 1)
            raise
    for column, (_, offset) in zip(dataset.columns[first:], cells, strict=True):
        column.line = line_no
        column.col = offset + 1


def _parse_header_cell(
    dataset: Dataset,
    cell: str,
    template: Template | None,
    seen: set[str],
    notes: list[MergeNote],
    line_no: int,
    limits: ParseLimits,
) -> None:
    """Parse one header cell and append its :class:`Column` (exactly one per call)."""
    cell = cell.strip()
    name, sep, type_raw = cell.partition(":")
    declared = bool(sep)
    name = name.strip()
    if not name:
        raise MdtyParseError("empty column name in header row")
    if name in seen:
        raise MdtyParseError(
            f"dataset {dataset.name!r}: duplicate column {name!r} — column names must be unique (§2)"
        )
    seen.add(name)
    if not declared:
        if template is None:
            raise MdtyParseError(f"header cell {cell!r} missing ':' — expected 'name: type'")
        parent = template.column(name)
        if parent is None:
            raise MdtyParseError(
                f"dataset {dataset.name!r}: column {name!r} is not defined by template {template.name!r}"
            )
        dataset.columns.append(
            Column(name=name, type_spec=parent.type_spec, origin=parent.origin, inherited=True)
        )
        return
    # Unescape the type expression so enum alternatives (``enum(a\|b)``)
    # survive the table-cell split — the spec escapes ``|`` inside cells.
    spec = parse_type_spec(unescape(type_raw), limits=limits)
    parent = template.column(name) if template is not None else None
    if parent is None or template is None:
        dataset.columns.append(Column(name=name, type_spec=spec))
        return
    column, merge_notes = resolve_column(parent, spec, template.merge, where=f"dataset {dataset.name!r}")
    notes.extend(MergeNote(note.severity, note.message, dataset.name, line_no) for note in merge_notes)
    dataset.columns.append(column)


def _apply_template(dataset: Dataset, templates: dict[str, Template]) -> None:
    """Resolve ``> template: name`` — dataset annotations merge with its own."""
    meta = dataset.metadata
    if meta is None or not meta.template:
        return
    template = templates.get(meta.template)
    if template is None:
        raise MdtyParseError(
            f"dataset {dataset.name!r}: unknown template {meta.template!r} (declare it before use)",
            line=meta.key_lines.get("template"),
        )
    meta.annotations = list(merge_annotations(meta.annotations, template.annotations))


_METADATA_FIELDS = (
    "format",
    "version",
    "description",
    "source",
    "count",
    "schema_url",
    "generated",
    "required",
    "template",
    "theme",
    "scheme",
    "layout",
)


def _merge_metadata(base: Metadata, extra: Metadata) -> None:
    """Fold a second metadata blockquote into the first (extra wins per key)."""
    for name in _METADATA_FIELDS:
        value = getattr(extra, name)
        if value is not None:
            setattr(base, name, value)
    base.extra.update(extra.extra)
    base.annotations.extend(extra.annotations)
    base.line = base.line or extra.line
    for key, number in extra.key_lines.items():
        if key.startswith("@"):
            base.key_lines.setdefault(key, number)  # the first annotation of a concept
        else:
            base.key_lines[key] = number  # a later key wins, like its value


__all__ = [
    "BLOCK_TYPE_RE",
    "FORMAT_VALUES",
    "LEGACY_VERSIONS",
    "SUPPORTED_VERSIONS",
    "Parsed",
    "declared_version",
    "metadata_from_lines",
    "parse",
    "parse_block_body",
    "parse_block_properties",
    "parse_document",
    "parse_embed_info",
    "parse_file",
    "strip_body_comments",
]
