"""Typed exception hierarchy for mdtyparse."""

from typing import Self


class MdtyError(Exception):
    """Base exception for all mdtyparse errors."""


class _LocatedError(MdtyError):
    """An error that can say where in the source text it happened.

    ``line`` is the 1-based source line (as split by :meth:`str.splitlines`)
    and ``column`` the 1-based character offset on that line; either is
    ``None`` when the position is unknown (a document built in memory, or a
    check with no single source position).  Both are keyword-only and
    additive: ``str(exc)`` is the message exactly as written, the position
    never leaks into it, so every existing message pin stays valid.
    """

    #: The stable machine code of this class of error (``mdty.<area>.<name>``); a raise site may
    #: pass a more specific one. Never part of ``str(exc)``.
    default_code: str = "mdty.parse.syntax"

    def __init__(
        self,
        message: str = "",
        *,
        line: int | None = None,
        column: int | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.line = line
        self.column = column
        self.code = code or self.default_code

    def locate(self, line: int, column: int | None = None) -> Self:
        """Attach a position unless the error already carries one (the innermost wins)."""
        if self.line is None:
            self.line = line
            self.column = column
        return self


class MdtyParseError(_LocatedError):
    """Malformed TMD syntax — bad rows, headers, or structure."""

    default_code = "mdty.parse.syntax"


class MdtyTypeError(_LocatedError):
    """Invalid type declaration or unparseable literal value."""

    default_code = "mdty.type.syntax"


class LimitError(MdtyParseError):
    """A named :class:`~bdutils_mdtyparse.language.limits.ParseLimits` bound was exceeded.

    ``limit`` is the limit's name (``rows_per_dataset``), ``maximum`` its value and ``actual`` what
    the input needed (``None`` when the check stops at the bound and never counts past it). The
    ``code`` is ``mdty.limit.<name>``. Raised by strict parsing and rendering; recover mode turns
    it into an issue and stops reading (nothing past the bound is allocated).
    """

    def __init__(
        self,
        limit: str,
        maximum: int,
        actual: int | None = None,
        *,
        line: int | None = None,
        column: int | None = None,
    ) -> None:
        shown = f"{actual} > {maximum}" if actual is not None else f"more than {maximum}"
        super().__init__(
            f"limit {limit} exceeded: {shown}", line=line, column=column, code=f"mdty.limit.{limit}"
        )
        self.limit = limit
        self.maximum = maximum
        self.actual = actual


class MdtyValidationError(MdtyError):
    """Constraint violations found by :func:`bdutils_mdtyparse.validate`."""


class MdtyConversionError(MdtyError):
    """Unknown conversion target, or a document a converter cannot render."""


class MdtyFileError(MdtyError):
    """File not found or unreadable."""


class MdtyIncludeError(MdtyError):
    """An include could not be expanded: no resolver answers it, a cycle, a bound, or a name that clashes."""
