"""The finding type's own helpers — the spellings a host, an editor and a report share."""

from __future__ import annotations

from bdutils_mdtyparse.codes import Severity
from bdutils_mdtyparse.language.issue import Issue


def _issue(severity: str = Severity.WARNING, *, row: int | None = None, **kwargs: object) -> Issue:
    return Issue(severity=severity, dataset=None, column=None, row=row, message="m", **kwargs)  # type: ignore[arg-type]


def test_is_error_names_the_claim():
    """``is_error`` says the document's claim is false — severity stays the source of truth."""
    assert _issue(severity=Severity.ERROR).is_error
    assert not _issue(severity=Severity.WARNING).is_error
    assert not _issue(severity=Severity.INFO).is_error


def test_row1_counts_the_way_a_reader_does():
    assert _issue(row=0).row1 == 1
    assert _issue(row=4).row1 == 5
    assert _issue().row1 is None


def test_where_shows_what_is_known():
    assert _issue(line=7, col=4, source="units/hero.mdty").where() == "units/hero.mdty:7:4"
    assert _issue(line=7).where() == "7"
    assert _issue(line=7, source="manifest.mdty").where() == "manifest.mdty:7"
    assert _issue().where() == ""
