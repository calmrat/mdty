"""Shared fixtures for the mdtyparse suite.

The CLI installs a rotating DEBUG log under ``settings.logs_dir``, which defaults
to the real tenant home (``~/.bdutils/mdtyparse/logs``). Anything that invokes the
CLI therefore creates directories and log files in the developer's home, and the
result depends on whatever that machine's config happens to say. Pointing the
setting at a temp dir keeps the suite isolated and deterministic.
"""

import pytest


@pytest.fixture(autouse=True)
def isolated_logs_dir(tmp_path, monkeypatch):
    """Send the CLI's log file to a temp dir instead of the real home."""
    monkeypatch.setenv("MDTY_LOGS_DIR", str(tmp_path / "logs"))
    # `cli.settings.load_settings()` memoises its result, so clear the cache to
    # make sure this test's env is the one that gets read.
    monkeypatch.setattr("bdutils_mdtyparse.cli.settings._settings_cache", None)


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
