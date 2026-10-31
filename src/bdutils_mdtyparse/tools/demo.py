"""The demo export — every example, every target, one generated tree (§10.12).

``examples/_demo/`` is **generated, never authored** (and git-ignored).  The
builder lives here rather than in the CLI layer so it is typed and linted with
the rest of the reference implementation; ``.setup/scripts/rebuild.py`` is the
clizero-based command that calls it, and the tests call it directly.

The html export is a *browsable mirror*: each page sits next to its ``.mdty``
source and ``examples/README.md`` is copied in, which is exactly what the card
links in the gallery resolve to.
"""

import json
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from ..exceptions import MdtyError
from ..language.parser import parse, parse_file
from ..plugins import default_registry

#: The targets docsparse's plugin brings (``mdty.docsparse``) — binary, slow, opt-in. mdtyparse cannot import docsparse (docsparse depends on
#: it), so the words are spelled here and PINNED to docsparse's ``RenderTarget`` by ``docsparse/tests/test_mdty_plugin.py``.
DOCUMENT_TARGETS: tuple[str, ...] = ("pdf", "docx", "xlsx")


@dataclass(frozen=True, slots=True)
class Target:
    """One export target, and whether its format can link to a sibling file.

    ``links`` decides how the directory is indexed: a format that can carry a
    hyperlink gets an index *in its own type* (``index.html``, ``index.md``,
    written from the same data the export was), while one that cannot — a JSON
    blob, a CSV, a deck built from data rows, a rendered document —
    gets the plain-Markdown baseline ``index.md``, which every reader opens.
    """

    name: str
    directory: str
    suffix: str
    links: bool

    @property
    def index(self) -> str:
        """The index file name for this target's directory."""
        return f"index{self.suffix}" if self.links else "index.md"


#: Every target a rebuild can write.  The filesystem layout is part of the
#: contract — ``html/`` is the browsable mirror, ``revealjs/`` the deck.
TARGETS: tuple[Target, ...] = (
    Target("html", "html", ".html", links=True),
    Target("md", "md", ".md", links=True),
    Target("mdty", "mdty", ".mdty", links=False),
    Target("reveal", "revealjs", ".reveal.html", links=False),
    Target("json", "json", ".json", links=False),
    Target("csv", "csv", ".csv", links=False),
    Target("pdf", "pdf", ".pdf", links=False),
    Target("docx", "docx", ".docx", links=False),
    Target("xlsx", "xlsx", ".xlsx", links=False),
)

#: The targets every build can write — docsparse's documents not needed.
STATIC_TARGETS: tuple[str, ...] = tuple(t.name for t in TARGETS if t.name not in DOCUMENT_TARGETS)

ALL_TARGETS: tuple[str, ...] = tuple(t.name for t in TARGETS)


@dataclass(frozen=True)
class Export:
    """One written file: the example, the target, where it landed, how big."""

    example: str  # path relative to examples/
    target: str
    path: Path
    size: int


def available_targets() -> tuple[str, ...]:
    """The export targets this build can write, in the canonical order.

    A target counts as available when a plugin registered a converter for it —
    so docsparse's documents appear exactly when its plugin loaded, which the
    registry already decided at load time.
    """
    registered = set(default_registry().targets())
    return tuple(name for name in ALL_TARGETS if name in registered)


def target(name: str) -> Target:
    """The declaration for *name* — one lookup, no guessing."""
    for spec in TARGETS:
        if spec.name == name:
            return spec
    raise MdtyError(f"unknown target {name!r} (known: {', '.join(ALL_TARGETS)})")


def exports_for(target_name: str) -> tuple[str, str]:
    """``(directory, suffix)`` for a target id."""
    spec = target(target_name)
    return spec.directory, spec.suffix


def find_examples(examples: Path, only: Sequence[str] = ()) -> list[Path]:
    """Every ``*.mdty`` under *examples*, filtered by the ``--only`` globs."""
    found = sorted(path for path in examples.rglob("*.mdty") if "_demo" not in path.parts)
    if not only:
        return found
    return [path for path in found if any(path.relative_to(examples).match(pattern) for pattern in only)]


def rebuild(
    examples: Path,
    out: Path,
    targets: Sequence[str] = STATIC_TARGETS,
    only: Sequence[str] = (),
    clean: bool = False,
) -> list[Export]:
    """Write every example in *targets* under *out*; return what was written.

    Deliberately quiet — no printing: the caller renders the summary and the
    manifest is the machine-readable record of the same run.
    """
    unknown = [name for name in targets if name not in available_targets()]
    if unknown:
        available = ", ".join(available_targets())
        raise MdtyError(f"target(s) {', '.join(unknown)} have no converter in this build (have: {available})")
    if clean and out.exists():
        shutil.rmtree(out)
    registry = default_registry()
    written: list[Export] = []
    for path in find_examples(examples, only):
        relative = path.relative_to(examples)
        document = parse_file(path)
        for name in targets:
            spec = target(name)
            destination = out / spec.directory / relative.with_suffix(spec.suffix)
            destination.parent.mkdir(parents=True, exist_ok=True)
            rendered = registry.convert(document, name)
            payload = rendered.encode("utf-8") if isinstance(rendered, str) else rendered
            destination.write_bytes(payload)
            written.append(Export(relative.as_posix(), name, destination, len(payload)))
            if spec.directory == "html":
                # Keep the source beside its page: the gallery's cards link to
                # `../basics/<name>.mdty`, which only resolves in the mirror.
                shutil.copyfile(path, out / spec.directory / relative)
    (out / "html").mkdir(parents=True, exist_ok=True)
    readme = examples / "README.md"
    if readme.exists():
        shutil.copyfile(readme, out / "html" / "README.md")
    indexes = _write_indexes(out, written)
    _write_manifest(out, written)
    _write_index(out, written, indexes)
    return written


def _write_indexes(out: Path, written: Sequence[Export]) -> list[Path]:
    """One index per target directory — the catalog for that target.

    The index is written *in the target's own type* when the format can
    hyperlink a sibling file, and as the plain-Markdown baseline when it
    cannot (``Target.links``): an index.json or index.csv nobody can click
    would be worse than a Markdown list every reader opens.
    """
    indexes: list[Path] = []
    for spec in TARGETS:
        entries = [export for export in written if export.path.relative_to(out).parts[0] == spec.directory]
        if not entries:
            continue
        path = out / spec.directory / spec.index
        path.parent.mkdir(parents=True, exist_ok=True)
        if spec.links and spec.suffix == ".html":
            path.write_text(_html_index(spec, entries, path), encoding="utf-8")
        else:
            path.write_text(_markdown_index(spec, entries, path), encoding="utf-8")
        indexes.append(path)
    return indexes


def _relative(child: Path, parent: Path) -> str:
    """The link from an index at *parent* to *child* — relative, POSIX."""
    return child.relative_to(parent).as_posix()


def _html_index(spec: Target, entries: Sequence[Export], path: Path) -> str:
    """The html index, built as a TMD document and rendered by the registry.

    Synthesizing a document (rather than hand-writing HTML) means the index is
    themed, self-contained and pinned like every other page — and its links go
    through the same ``cards`` binding the examples use.
    """
    rows = [f"| {export.example} | {_relative(export.path, path.parent)} |" for export in entries]
    document = parse(
        "\n".join(
            [
                "> format: mdty",
                "> version: 1.0",
                f"> title: {spec.name} export",
                f"> description: {len(entries)} example(s), exported as {spec.name}.",
                f"> count: {len(entries)}",
                "",
                "# Examples",
                "",
                "| example: str | file: str |",
                "|---|---|",
                *rows,
                "",
                "```cards",
                "title: example",
                "body: file",
                "href: file",
                "columns: 3",
                "heading: Every example, exported",
                "```",
            ]
        )
    )
    # ``html`` is a text target by construction; the converter signature allows
    # bytes because other targets (pdf, docx, xlsx) really return them.
    return cast("str", default_registry().convert(document, "html"))


def _markdown_index(spec: Target, entries: Sequence[Export], path: Path) -> str:
    """The Markdown index — the baseline, and the md target's own type."""
    lines = [
        f"# {spec.name} export",
        "",
        "Generated by `.setup/scripts/rebuild.py` — the index for this target:",
        f"{len(entries)} example(s).",
    ]
    if not spec.links:
        lines.append(f"The `{spec.name}` format cannot hyperlink a sibling file, so the index is Markdown.")
    lines += ["", "| example | file |", "|---|---|"]
    for export in entries:
        relative = _relative(export.path, path.parent)
        lines.append(f"| `{export.example}` | [`{relative}`]({relative}) |")
    return "\n".join(lines) + "\n"


def _write_manifest(out: Path, written: Sequence[Export]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    manifest = [
        {
            "example": export.example,
            "target": export.target,
            "path": export.path.relative_to(out).as_posix(),
            "bytes": export.size,
        }
        for export in written
    ]
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def _write_index(out: Path, written: Sequence[Export], indexes: Sequence[Path]) -> None:
    lines = [
        "# Demo export",
        "",
        "Generated by `.setup/scripts/rebuild.py` — do not edit, re-run it instead.",
        "Each html page sits next to its `.mdty` source, so the catalog links resolve;",
        "each target directory carries its own index (see below).",
        "",
        f"- examples: {len({export.example for export in written})}",
        f"- files: {len(written)}",
        "",
        "| target | index |",
        "|---|---|",
    ]
    lines += [f"| `{path.parent.name}` | `{path.name}` |" for path in indexes]
    lines += ["", "| example | target | path |", "|---|---|---|"]
    lines += [
        f"| `{export.example}` | {export.target} | `{export.path.relative_to(out).as_posix()}` |"
        for export in written
    ]
    (out / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
