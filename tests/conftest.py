"""Shared fixtures for the mdtyparse suite.

The CLI installs a rotating DEBUG log under ``settings.logs_dir``, which defaults
to the real tenant home (``~/.bdutils/mdtyparse/logs``). Anything that invokes the
CLI therefore creates directories and log files in the developer's home, and the
result depends on whatever that machine's config happens to say. Pointing the
setting at a temp dir keeps the suite isolated and deterministic.
"""

import sys

import pytest

from bdutils_mdtyparse.plugins.registry import default_registry, reset_registry


@pytest.fixture(scope="session", autouse=True)
def isolated_logs_dir(tmp_path_factory):
    """Send the CLI's log file to a temp dir instead of the real home (one dir for the whole run).

    Session-scoped on purpose: a per-test ``tmp_path`` + ``monkeypatch`` pair cost ~2 M instructions
    on each of the ~900 default-lane tests, none of which touches the CLI; the log file is the only
    thing the dir holds, so sharing it between tests leaks nothing.
    """
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MDTY_LOGS_DIR", str(tmp_path_factory.mktemp("mdty") / "logs"))
        yield


@pytest.fixture(scope="session", autouse=True)
def standard_registry_only():
    """The process-wide registry of the whole run holds the standard plugins and nothing a host installed.

    ``default_registry()`` also loads the entry-point group, i.e. whatever packages the workspace publishes
    (docsparse's document targets, factszero's kind...): importing those costs ~0.8 G instructions in the first
    test that asks, and makes every test depend on which packages happen to be installed. What the default lane
    gave up (a registry of the standard packs plus the real publishers, consistent: ``problems() == []``, every
    non-standard target owned by a loaded publisher) is asserted by the integration test
    ``test_load_entry_points_registers_what_the_workspace_publishes``, which builds that registry itself.
    """
    reset_registry()
    default_registry(load_plugins=False)
    yield
    reset_registry()


def pytest_runtest_setup(item):
    """Forget the CLI's memoised settings before every test, so this test's environment is the one read.

    ``cli.settings.load_settings()`` caches its result. A plain hook (not a fixture) and a lookup in
    ``sys.modules``: a test that never imported the CLI pays nothing, and one that did starts clean.
    """
    cli_settings = sys.modules.get("bdutils_mdtyparse.cli.settings")
    if cli_settings is not None:
        cli_settings._settings_cache = None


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
