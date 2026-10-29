#!/usr/bin/env python3
"""Rebuild the demo export of every example — ``examples/_demo/``.

One command, every shipped document, every static target::

    python .setup/scripts/rebuild.py                 # html, md, mdty, reveal, json, csv
    python .setup/scripts/rebuild.py --to html       # just the pages
    python .setup/scripts/rebuild.py --only 'charts/*'
    python .setup/scripts/rebuild.py --documents     # + pdf/docx/xlsx (needs docsparse)
    python .setup/scripts/rebuild.py --clean         # wipe the tree first

The tree is generated, never authored (``examples/_demo/`` is git-ignored):

    examples/_demo/
      html/<category>/<name>.html   (+ the .mdty source beside it, so the
                                     catalog's relative links resolve)
      md/… mdty/… revealjs/… json/… csv/… pdf/… docx/… xlsx/…
      README.md                    the index of what was written
      manifest.json                machine-readable: example, target, path, bytes

The layout and the writing itself live in ``bdutils_mdtyparse.tools.demo`` (typed
and tested with the rest of the reference implementation); this script is the
clizero-based command around it, and ``.setup/serve-demo.sh`` calls it.  Needs
the workspace venv on ``PATH`` (``python``/``python3`` with the package
installed); run it from anywhere — paths resolve against the repository.
"""

from __future__ import annotations

from pathlib import Path

import typer
from bdutils_clizero.console import console
from bdutils_clizero.errors import make_clean_errors
from bdutils_clizero.logging import configure_logging_level
from bdutils_corezero.logging import get_logger

from bdutils_mdtyparse import MdtyError
from bdutils_mdtyparse.tools.demo import STATIC_TARGETS, available_targets, rebuild

REPO = Path(__file__).resolve().parents[2]
EXAMPLES = REPO / "examples"
DEFAULT_OUT = EXAMPLES / "_demo"

#: Kept as a constant so the default argument stays a literal (B008).
TARGET_HELP = f"Target to export (repeatable); default {', '.join(STATIC_TARGETS)}"

log = get_logger("mdtyparse.rebuild")
clean_errors = make_clean_errors(MdtyError, OSError, log=log)

app = typer.Typer(name="rebuild", help="Rebuild examples/_demo/ (every example per target).")


@app.command()
@clean_errors
def main(
    out: Path = typer.Option(DEFAULT_OUT, "--out", help="Where the demo tree is written"),
    to: list[str] = typer.Option([], "--to", help=TARGET_HELP),
    only: list[str] = typer.Option([], "--only", help="Only examples matching this glob (repeatable)"),
    documents: bool = typer.Option(False, "--documents", help="Also export pdf/docx/xlsx (needs docsparse)"),
    clean: bool = typer.Option(False, "--clean", help="Remove the output tree first"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show INFO level logs"),
    debug: bool = typer.Option(False, "--debug", help="Show DEBUG level logs"),
) -> None:
    """Rebuild ``examples/_demo/``: every example, every target."""
    configure_logging_level(verbose=verbose, debug=debug)
    targets = tuple(to) if to else (available_targets() if documents else STATIC_TARGETS)
    written = rebuild(examples=EXAMPLES, out=out, targets=targets, only=only, clean=clean)
    examples = len({export.example for export in written})
    rendered = ", ".join(sorted({export.target for export in written}))
    console.print(
        f"[green]{len(written)} file(s)[/] from [bold]{examples}[/] example(s) → {out}  [dim]({rendered})[/]"
    )
    console.print(f"[dim]index: {out / 'README.md'} · manifest: {out / 'manifest.json'}[/]")


if __name__ == "__main__":
    app()
