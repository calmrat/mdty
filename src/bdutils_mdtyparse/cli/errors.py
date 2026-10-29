"""CLI console helpers — rich console + clean error decorator."""

import functools
from collections.abc import Callable
from typing import cast

import typer
from pydantic import ValidationError
from rich.console import Console

from bdutils_mdtyparse.exceptions import (
    MdtyConversionError,
    MdtyError,
    MdtyFileError,
    MdtyParseError,
    MdtyTypeError,
    MdtyValidationError,
)

console = Console()

_PREFIXES: list[tuple[type[MdtyError], str]] = [
    (MdtyFileError, "File error:"),
    (MdtyParseError, "Parse error:"),
    (MdtyTypeError, "Type error:"),
    (MdtyValidationError, "Validation error:"),
    (MdtyConversionError, "Conversion error:"),
]


def clean_errors[F: Callable[..., object]](func: F) -> F:
    """Wrap a CLI command so project errors print one red line + exit 1."""

    @functools.wraps(func)
    def wrapper(*args: object, **kwargs: object) -> object:
        try:
            return func(*args, **kwargs)
        except MdtyError as exc:
            prefix = next((p for t, p in _PREFIXES if isinstance(exc, t)), "Error:")
            console.print(f"[bold red]{prefix}[/bold red] {exc}")
            raise typer.Exit(code=1) from exc
        except ValidationError as exc:
            # A settings value the environment cannot satisfy (an `MDTY_LOGS_DIR` outside the home and temp
            # roots, a log level that is not a level): a usage problem, so a usage exit code — never a traceback.
            console.print(f"[bold red]Configuration error:[/bold red] {_settings_reason(exc)}")
            raise typer.Exit(code=2) from exc

    return cast(F, wrapper)


def _settings_reason(exc: ValidationError) -> str:
    """The first settings complaint in pydantic's own words, without the URL-and-inputs essay."""
    error = exc.errors()[0]
    field = ".".join(str(part) for part in error.get("loc", ()))
    reason = str(error.get("msg", "invalid value")).removeprefix("Value error, ")
    return f"{field}: {reason}" if field else reason
