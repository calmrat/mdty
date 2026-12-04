"""Shared fixtures and process hooks for the mdtyparse suite.

What every test of this suite runs against (installed before the suite's first test, handed back after its last):

* **A standard-only plugin registry.** The default lane (and the whole suite) sees the standard plugin packs and
  nothing a host installed: no docsparse document targets (docx/pdf/xlsx), no factszero or design kinds, whatever
  packages the workspace publishes. ``default_registry()`` would also import the entry-point group, which costs
  ~0.8 G instructions in the first test that asks and makes every test depend on what happens to be installed.
  The registry a host really gets (standard packs + the real publishers, consistent: ``problems() == []``, every
  non-standard target owned by a loaded publisher) is asserted by the integration test
  ``test_load_entry_points_registers_what_the_workspace_publishes``, which builds it itself.
* **An isolated log directory.** The CLI installs a rotating DEBUG log under ``settings.logs_dir``, which defaults
  to the real tenant home (``~/.bdutils/mdtyparse/logs``). Anything that invokes the CLI would create directories
  and log files in the developer's home, and the result would depend on whatever that machine's config says.
  Pointing ``MDTY_LOGS_DIR`` at a temp dir keeps the suite isolated and deterministic.

Both are process-global (a module-level registry, an environment variable), and ``scripts/test-all.sh`` runs several
suites in ONE pytest process, so they are installed and removed by hooks that watch the suite's boundaries rather
than by session-scoped fixtures: a session fixture lives until the whole process ends and would hand every suite
that runs after this one a standard-only registry and a ``MDTY_LOGS_DIR`` of its own, and a cached one cannot be
re-installed when this suite's tests come back later in the same process.
"""

import os
import sys
import tempfile
from pathlib import Path

import pytest

from bdutils_mdtyparse.plugins.registry import default_registry, reset_registry

_TESTS_DIR = Path(__file__).resolve().parent
_LOGS_DIR_ENV = "MDTY_LOGS_DIR"


class _Installed:
    """What the suite put in place and what to give back: the temp dir and the variable's prior value."""

    def __init__(self) -> None:
        self.logs = tempfile.TemporaryDirectory(prefix="mdty-logs-")
        self.env_before = os.environ.get(_LOGS_DIR_ENV)
        os.environ[_LOGS_DIR_ENV] = str(Path(self.logs.name) / "logs")
        reset_registry()
        default_registry(load_plugins=False)

    def hand_back(self) -> None:
        """Restore the variable (unset it when it was unset), drop the registry, forget the CLI's settings."""
        if self.env_before is None:
            os.environ.pop(_LOGS_DIR_ENV, None)
        else:
            os.environ[_LOGS_DIR_ENV] = self.env_before
        reset_registry()
        _forget_cli_settings()
        self.logs.cleanup()


_installed: _Installed | None = None


def _forget_cli_settings() -> None:
    """``cli.settings.load_settings()`` memoises its result: clear it so the next read sees the current environment.

    A lookup in ``sys.modules`` rather than an import: a process that never imported the CLI pays nothing.
    """
    cli_settings = sys.modules.get("bdutils_mdtyparse.cli.settings")
    if cli_settings is not None:
        cli_settings._settings_cache = None


def _in_this_suite(item: pytest.Item) -> bool:
    # The resolved comparison only runs at a real boundary (or under a symlinked checkout): the common case is a prefix test.
    return item.path.is_relative_to(_TESTS_DIR) or item.path.resolve().is_relative_to(_TESTS_DIR)


def _hand_back() -> None:
    global _installed
    if _installed is not None:
        _installed.hand_back()
        _installed = None


def pytest_runtest_setup(item):
    """Install the suite's process state (once per stretch of this suite's tests); forget the CLI's settings per test.

    Pytest calls this hook only for items under this directory (a conftest's hooks are scoped to its tree), so a
    process that has moved on to another suite never reaches it; the stretch is closed by ``pytest_runtest_teardown``.
    """
    global _installed
    if _installed is None:
        _installed = _Installed()
    _forget_cli_settings()


def pytest_runtest_teardown(item, nextitem):
    """After the last test of a stretch (nothing follows, or the next test lives outside this suite) give the process back as found."""
    if nextitem is None or not _in_this_suite(nextitem):
        _hand_back()


def pytest_sessionfinish(session):
    """A session that stops early (``-x``, an interrupt) never reaches the last test's teardown: hand back here too (idempotent)."""
    _hand_back()


@pytest.fixture
def mdty_cli():
    """Invoke the ``mdty`` Typer app in-process: ``mdty_cli(["version"])`` -> ``Result``.

    The app import is the single most expensive thing in the suite (it pulls corezero
    settings), so it is deferred to the first CLI test; this fixture is listed in
    ``bdutils_integration_fixtures``, which keeps every user of it out of the default lane.
    """
    from typer.testing import CliRunner

    from bdutils_mdtyparse.cli.app import app

    runner = CliRunner()
    return lambda args: runner.invoke(app, args)
