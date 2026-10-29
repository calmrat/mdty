"""The finding type — what validation, a recovering parse and lint all report."""

from dataclasses import dataclass, field

from ..codes import Severity


@dataclass(frozen=True)
class Issue:
    """A single finding — from validation, from a recovering parse, or from lint.

    ``code`` is the stable machine-readable rule id (``mdty.type.enum``, see
    :class:`~bdutils_mdtyparse.codes.Code`; lint keeps its ``security.*``/``html.*`` families):
    it never changes meaning, the message may be reworded. ``severity`` is ``error`` (the
    document's claim is false), ``warning`` (a gap in the extension surface) or ``info``.

    ``line`` / ``col`` say where in the source text the finding is: the 1-based line (lines
    break on LF, CRLF or a lone CR only) and the 1-based character offset on it, ``end_line`` /
    ``end_col`` where it ends. They are ``None`` for a document built in memory, and ``col`` is
    ``None`` whenever the finding is about a whole line rather than one cell — a block, a
    metadata key, a dataset. (Note ``column`` stays the column *name*.) ``source`` names the
    document the finding belongs to: the included document's reference when the finding came from
    an expanded include, or the file a host read the text from. None of these positions take part
    in equality: where a finding sits does not change what it says.
    """

    severity: str  # Severity: "error" | "warning" | "info"
    dataset: str | None
    column: str | None
    row: int | None  # 0-based
    message: str
    line: int | None = field(default=None, compare=False)
    col: int | None = field(default=None, compare=False)
    code: str | None = None
    end_line: int | None = field(default=None, compare=False)
    end_col: int | None = field(default=None, compare=False)
    source: str | None = field(default=None, compare=False)

    @property
    def is_error(self) -> bool:
        """Whether the finding says the document's claim is false (not a gap to report)."""
        return self.severity == Severity.ERROR

    def where(self) -> str:
        """``source:line:col`` as far as it is known — what an editor, a log line or an API error shows."""
        parts = [self.source] if self.source else []
        if self.line is not None:
            parts.append(str(self.line))
            if self.col is not None:
                parts.append(str(self.col))
        return ":".join(parts)

    @property
    def row1(self) -> int | None:
        """The row as a reader counts it (1-based), ``None`` when the finding is not about a row."""
        return None if self.row is None else self.row + 1

    def to_jsonable(self) -> dict[str, object]:
        """The finding as plain JSON values (what ``mdty validate --json`` prints per issue)."""
        return {
            "severity": str(self.severity),
            "code": self.code,
            "dataset": self.dataset,
            "column": self.column,
            "row": self.row,
            "line": self.line,
            "col": self.col,
            "end_line": self.end_line,
            "end_col": self.end_col,
            "source": self.source,
            "message": self.message,
        }


__all__ = ["Issue"]
