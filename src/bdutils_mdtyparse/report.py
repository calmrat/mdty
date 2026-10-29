"""The mdty findings as the one report shape (checks plan §46 D3/D6/D8): ``mdty lint --level … --groups …``.

:func:`~bdutils_mdtyparse.lint.lint` and :func:`~bdutils_mdtyparse.validate.validate` return
:class:`~bdutils_mdtyparse.language.issue.Issue` s — this package's own finding type, shared with the parser and
the editor.  This module is the ONE place they become a :class:`~bdutils_checkszero.CheckReport`: the label is the
issue's stable ``code``, the position its ``line``/``col``/``source``, and the grade comes from the checks manifest
at the running :class:`~bdutils_checkszero.Level` — so the same document reports ``info`` for a draft and ``error``
at a publish gate, and a group the level switches off is dropped from the report.

The issue's own severity (what the rule itself calls the finding) is not part of the shared report — the report
carries the *level's* grade, which is what a door acts on.  The CLI keeps the document's own verdict as its exit
code (see ``cli/app.py``): a rule that calls something an error still fails the command.
"""

from dataclasses import replace

from bdutils_checkszero import (
    CheckKind,
    CheckReport,
    Finding,
    Group,
    Level,
    Where,
    build_report,
)

from .codes import Severity
from .language.issue import Issue
from .protocol import PROTOCOL_VERSION

__all__ = ["ENGINE_VERSION", "finding_of", "report_of"]

#: The engine version a report carries: this package's protocol identity, so "which parser judged this" travels
#: with the report (``engine_version``) next to the checks manifest's ``check_set_version``.
ENGINE_VERSION = f"mdty.{PROTOCOL_VERSION}"


def finding_of(issue: Issue) -> Finding:
    """One issue as a graded-able finding: its code as the label, its context as params and its position.

    ``dataset``/``column``/``row`` ride as params (a message template may name them), the position as a
    :class:`~bdutils_checkszero.Where` — the same fields ``mdty validate --json`` prints per issue.
    """
    params: dict[str, object] = {}
    for key, value in (
        ("dataset", issue.dataset),
        ("column", issue.column),
        ("row", issue.row1),
        ("end_line", issue.end_line),
        ("end_col", issue.end_col),
    ):
        if value is not None:
            params[key] = value
    return Finding(
        label=issue.code or "",
        message=issue.message,
        where=Where(location=issue.dataset or "", line=issue.line, col=issue.col, source=issue.source or ""),
        params=params,
    )


def report_of(
    issues: list[Issue],
    *,
    level: Level | str = Level.REVIEW,
    groups: tuple[str, ...] | None = None,
    kind: CheckKind = CheckKind.SCREEN,
) -> CheckReport:
    """Every issue as one report at ``level``, optionally narrowed to ``groups`` (a client's own view).

    A label the manifest does not declare is a :class:`~bdutils_checkszero.ChecksDataError` — the manifest is the
    one place a check is declared (``tests/test_lint.py`` binds every code this package can emit to it).
    """
    report = build_report(
        (finding_of(issue) for issue in issues),
        kind=kind,
        level=level,
        engine_version=ENGINE_VERSION,
    )
    if groups is None:
        return report
    wanted = {Group(group) for group in groups}
    return replace(report, findings=tuple(f for f in report.findings if f.group in wanted))


def own_error(issues: list[Issue]) -> bool:
    """Whether any issue carries the rule's own ``error`` severity (the document's own verdict, not the level's)."""
    return any(issue.severity == Severity.ERROR.value for issue in issues)
