"""Logging configuration — loguru, consistent across the bdutils projects.

Convention (same shape in capsulecrm / agentszero / docsparse):
  * The project's own loguru loggers follow ``level`` (default ``INFO``).
  * The stdlib root logger is pinned to ``WARNING`` so third-party libraries
    never flood the console, even at DEBUG.
  * DEBUG is the equivalent of a ``--verbose`` run: set ``MDTY_LOG_LEVEL=DEBUG``.

This is a thin wrapper around the shared sink setup in
``bdutils_corezero.logging.loguru_rich`` — see that module for the actual
sink implementation.
"""

from pathlib import Path

from bdutils_corezero.logging.loguru_rich import configure_logging as _configure_logging
from bdutils_corezero.logging.loguru_rich import get_logger as _get_logger

_LOGGER_NAME = "mdtyparse"


def configure_logging(level: str = "INFO", *, logs_dir: Path | None = None) -> None:
    """Install loguru sinks for the mdtyparse CLI.

    Args:
        level: Log level for the app's own loggers (INFO default, DEBUG for verbose).
        logs_dir: If given, also write a rotating DEBUG log file under this dir.
    """
    log_file = logs_dir / "mdtyparse.log" if logs_dir is not None else None
    _configure_logging(_LOGGER_NAME, level=level, log_file=log_file, backup_count=5)


def get_logger(name: str):
    """Per-module logger bound with the tenant prefix — same API surface as
    stdlib logging.Logger (.info/.debug/.warning/.error/.exception)."""
    return _get_logger(f"{_LOGGER_NAME}.{name}")
