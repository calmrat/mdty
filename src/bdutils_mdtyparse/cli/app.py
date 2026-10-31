"""mdtyparse CLI — parse, validate, lint, and convert Typed Markdown files.

mdty parse    <file.mdty>   # parse + print datasets (rich tables)
mdty validate <file.mdty>   # parse + run all validation checks (exit 1 on errors)
mdty lint     <file.mdty>   # strict + security checks on the source AND its rendered html fragment
mdty convert  <file.mdty> --to {json,csv,md,html}   # plugin-provided converters
mdty to-json  <file.mdty>   # emit JSON (sentinels as "MISSING"/"UNKNOWN"/"N/A")
mdty to-csv   <file.mdty>   # flatten to CSV (dot-path columns)
mdty info     <file.mdty>   # datasets, columns, types, row counts
mdty concepts tree|search|show   # the indexed concept taxonomy
mdty plugins  list|info          # installed plugins, their concepts and targets
"""

import json
import re
import sys
from dataclasses import replace
from pathlib import Path

import typer
from bdutils_checkszero import CheckReport, Group, Level, compare
from bdutils_corezero.units import BYTES_PER_KIB, BYTES_PER_MIB
from rich.table import Table

from bdutils_mdtyparse import __version__
from bdutils_mdtyparse.codes import Code, Severity
from bdutils_mdtyparse.exceptions import MdtyError
from bdutils_mdtyparse.includes import FileResolver
from bdutils_mdtyparse.includes import expand as expand_includes
from bdutils_mdtyparse.kinds import check_kind, document_kind, document_kind_version, kind_skeleton
from bdutils_mdtyparse.language.annotations import Annotation
from bdutils_mdtyparse.language.jsonable import to_jsonable_document
from bdutils_mdtyparse.language.models import Column, Document
from bdutils_mdtyparse.language.parser import SUPPORTED_VERSIONS, parse_file
from bdutils_mdtyparse.language.parser import parse as parse_text
from bdutils_mdtyparse.language.writer import write_document
from bdutils_mdtyparse.lint import html_screen_available, lint_html
from bdutils_mdtyparse.lint import lint as run_lint
from bdutils_mdtyparse.logging_config import configure_logging
from bdutils_mdtyparse.plugins import ConvertOptions, PluginRegistry, default_registry
from bdutils_mdtyparse.protocol import PROTOCOL_VERSION
from bdutils_mdtyparse.report import own_error, report_of
from bdutils_mdtyparse.validate import Issue
from bdutils_mdtyparse.validate import validate as run_validate
from bdutils_mdtyparse.vocabulary import ConceptStatus
from bdutils_mdtyparse.vocabulary.resources import COLOR_TOKENS, DEFAULT_AVATAR_CHAIN, AvatarRequest

from .errors import clean_errors, console
from .settings import load_settings

#: A provider URL longer than this is cut when listed.
_URL_SHOWN_CHARS = 110
#: ...keeping this many characters before the ellipsis.
_ELLIPSIS_KEEP = 107

app = typer.Typer(
    name="mdty",
    help="mdtyparse — Typed Markdown v1.0 reference implementation: parse, "
    "validate and convert .mdty / .mdtyped documents.",
    no_args_is_help=True,
)
concepts_app = typer.Typer(name="concepts", help="The indexed concept taxonomy (§10).", no_args_is_help=True)
#: The `--status` values `mdty concepts search` accepts — the enum's own, so the two cannot drift.
_STATUS_VALUES = tuple(member.value for member in ConceptStatus)
syntaxes_app = typer.Typer(
    name="syntaxes", help="Declared syntaxes: id, MIME type, extensions, DSL.", no_args_is_help=True
)
blocks_app = typer.Typer(
    name="blocks", help="Declared block types and their property DSL.", no_args_is_help=True
)
kinds_app = typer.Typer(
    name="kinds", help="Declared document kinds: the shape a document claims (§10.14).", no_args_is_help=True
)
templates_app = typer.Typer(
    name="templates", help="Templates declared in a document (§10.6).", no_args_is_help=True
)
plugins_app = typer.Typer(
    name="plugins", help="Installed plugins and their converters.", no_args_is_help=True
)
app.add_typer(concepts_app)
app.add_typer(syntaxes_app)
app.add_typer(blocks_app)
app.add_typer(kinds_app)
app.add_typer(templates_app)
app.add_typer(plugins_app)


@app.callback()
@clean_errors
def main(verbose: bool = typer.Option(False, "--verbose", help="Enable debug logging")) -> None:
    settings = load_settings()
    # Honour `settings.logs_dir` rather than re-deriving `MDTY_HOME / "logs"`:
    # the hardcoded path made the declared setting (and its MDTY_LOGS_DIR
    # override) dead config, and pinned every run — including tests — to the
    # real tenant home instead of wherever the caller pointed it.
    configure_logging("DEBUG" if verbose else settings.log_level, logs_dir=settings.logs_dir)


@app.command()
@clean_errors
def version() -> None:
    """Print the implementation, protocol, document and resource versions."""
    registry = default_registry()
    console.print(f"[bold]mdtyparse {__version__}[/bold] — reference implementation of Typed Markdown")
    console.print(f"  protocol: {PROTOCOL_VERSION} · document versions: {', '.join(SUPPORTED_VERSIONS)}")
    console.print(
        f"  plugins: {len(registry.plugins())} · concepts: {len(registry.taxonomy)} · "
        f"targets: {', '.join(sorted(registry.targets()))}"
    )
    console.print(
        f"  resources: {len(registry.themes())} themes · {len(registry.layouts())} layouts · "
        f"{len(registry.icons())} icons · {len(registry.emojis())} emoji"
    )
    for plugin in registry.plugins():
        console.print(f"    {plugin.info.id} {plugin.info.version} (protocol {plugin.info.support})")


# ── parse ──────────────────────────────────────────────────────────────────


@app.command()
@clean_errors
def parse(
    path: str = typer.Argument(..., help="Path to a .mdty / .mdtyped / .tmd file"),
) -> None:
    """Parse a TMD file and print each dataset as a rich table."""
    doc = parse_file(path)
    for ds in doc.datasets:
        console.print(f"[bold cyan]# {ds.name}[/bold cyan]")
        if ds.metadata is not None:
            template = f" template={ds.metadata.template}" if ds.metadata.template else ""
            console.print(
                f"  format={ds.metadata.format} version={ds.metadata.version} rows={len(ds.rows)}{template}"
            )
        if ds.annotations:
            console.print(f"  [dim]annotations: {_annotations_label(ds.annotations)}[/dim]")
        for block in ds.blocks:
            props = ", ".join(f"{k}={v}" for k, v in block.properties.items())
            console.print(f"  [dim]block {block.type}: {props or '(no properties)'}[/dim]")
        for embed in ds.embeds:
            console.print(
                f"  [dim]embed {embed.syntax} ({embed.encoding}, {embed.compression}, "
                f"{embed.source}, line {embed.line})[/dim]"
            )
        table = Table(show_header=True, header_style="bold magenta")
        for col in ds.columns:
            table.add_column(col.label)
        for row in ds.rows:
            table.add_row(*[str(v) for v in row])
        console.print(table)


def _annotations_label(annotations: tuple[Annotation, ...] | list[Annotation]) -> str:
    return ", ".join(str(a) for a in annotations)


# ── validate ───────────────────────────────────────────────────────────────


@app.command()
@clean_errors
def validate(
    path: str = typer.Argument(..., help="Path to a TMD file"),
    kind: str = typer.Option(
        "",
        "--kind",
        "-k",
        help="Check the document against this kind id instead of the one it declares (--kind '' keeps both: "
        "the declared kind wins when the document names one)",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Print one JSON object (ok, issues with line/col, or the parse error with its line and "
        "stable code) instead of the text report; the exit code is the same",
    ),
) -> None:
    """Parse a TMD file and run all validation checks. Exit 1 on any error."""
    if json_output:
        _validate_json(path, kind=kind or None)
        return
    doc = parse_file(path)
    issues = run_validate(doc, kind=kind or None)
    if not issues:
        console.print("[bold green]OK[/bold green] — no issues found.")
        return
    for issue in issues:
        sev = (
            "[bold red]error[/bold red]"
            if issue.severity == "error"
            else "[bold yellow]warning[/bold yellow]"
        )
        console.print(f"{sev} {issue.message}")
    errors = [i for i in issues if i.severity == "error"]
    if errors:
        raise typer.Exit(code=1)


def _validate_json(path: str, *, kind: str | None = None) -> None:
    """``validate --json``: a file that does not parse is a document too, with its position."""
    try:
        doc = parse_file(path)
    except MdtyError as exc:
        error: dict[str, object] = {
            "kind": type(exc).__name__,
            "message": str(exc),
            "line": getattr(exc, "line", None),
            "column": getattr(exc, "column", None),
            "code": getattr(exc, "code", None),
        }
        _emit_json({"ok": False, "error": error, "issues": []})
        raise typer.Exit(code=1) from exc
    issues = run_validate(doc, kind=kind)
    failed = any(i.severity == "error" for i in issues)
    _emit_json({"ok": not failed, "error": None, "issues": [i.to_jsonable() for i in issues]})
    if failed:
        raise typer.Exit(code=1)


def _emit_json(payload: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


@app.command()
@clean_errors
def expand(
    path: str = typer.Argument(..., help="Path to a TMD file"),
    resolve: str = typer.Option(
        "",
        "--resolve",
        "-r",
        help="Directory `file:` include references resolve under (default: the document's own directory)",
    ),
    at: str = typer.Option(
        "",
        "--at",
        help="The timestamp the provenance rows carry (ISO 8601; default: now) — pass it for a reproducible export",
    ),
    actor: str = typer.Option("", "--actor", help="Who asked for the expansion (the provenance rows' actor)"),
    out: str = typer.Option("", "--out", "-o", help="Write to this file instead of stdout"),
    json_output: bool = typer.Option(
        False, "--json", help="Print the expanded document as JSON instead of canonical text"
    ),
) -> None:
    """Fetch every include and print the expanded document (§2.6) — the text a preview or export renders.

    The stored document keeps its include fences; expanding is explicit.  `--resolve` says where `file:` refs
    are found (default: beside the document), `--at`/`--actor` are what the `imported` provenance rows record.
    """
    doc = parse_file(path)
    resolver = FileResolver(resolve or Path(path).resolve().parent)
    expanded = expand_includes(doc, resolver, at=at or None, actor=actor)
    if json_output:
        payload = json.dumps(to_jsonable_document(expanded), ensure_ascii=False, indent=2)
    else:
        payload = write_document(expanded)
    if out:
        Path(out).write_text(payload, encoding="utf-8")
        console.print(f"[green]wrote[/green] {out} ({len(payload.encode('utf-8'))} bytes)")
        return
    sys.stdout.write(payload if payload.endswith("\n") else payload + "\n")


@app.command()
@clean_errors
def format(
    path: str = typer.Argument(..., help="Path to a TMD file"),
    check: bool = typer.Option(
        False, "--check", help="Exit 1 when the file is not already canonical; write nothing"
    ),
    out: str = typer.Option("", "--out", "-o", help="Write to this file instead of stdout"),
) -> None:
    """Re-emit a document in canonical Typed Markdown (§9.1) — what a writer's output must equal."""
    text = Path(path).read_text(encoding="utf-8")
    canonical = write_document(parse_text(text))
    if check:
        if canonical == text:
            console.print(f"[bold green]canonical[/bold green] {path}")
            return
        console.print(f"[bold red]not canonical[/bold red] {path} — `mdty format {path}` re-emits it")
        raise typer.Exit(code=1)
    if out:
        Path(out).write_text(canonical, encoding="utf-8")
        console.print(f"[green]wrote[/green] {out} ({len(canonical.encode('utf-8'))} bytes)")
        return
    sys.stdout.write(canonical)


# ── lint ───────────────────────────────────────────────────────────────────


@app.command()
@clean_errors
def lint(
    path: str = typer.Argument(..., help="Path to a TMD file"),
    strict: bool = typer.Option(False, "--strict", help="Exit 1 on warnings too, not only errors"),
    no_html: bool = typer.Option(
        False, "--no-html", help="Skip rendering; lint the source only (no post-render checks)"
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Print the report as JSON (the shared CheckReport shape: kind, level, versions, findings with "
        "their label, position, group and severity) instead of the text report; the exit code is the same",
    ),
    level: Level = typer.Option(
        Level.REVIEW,
        "--level",
        help="The strictness level the report is graded at: the report carries the level's grades, and an "
        "error at that level fails the command (the document's own verdict always does)",
    ),
    groups: str = typer.Option(
        "",
        "--groups",
        help="Comma-separated policy groups to keep in the report (safety, accessibility, theme, layout, "
        "links, compatibility, semantics, size, compliance); empty keeps every group the level runs",
    ),
    compat: str = typer.Option(
        "",
        "--compat",
        help="Path to a stored report (a previous --json output): compare today's run against it and exit 1 "
        "only on drift — a finding that changed while the engine and check-set versions did not. The stored "
        "report's own level is the lens, so --level/--groups do not affect the comparison",
    ),
) -> None:
    """Parse a TMD file, run the strict/security source checks, then render the
    html fragment and lint that output too (pre- and post-render validation).

    The report is graded at ``--level`` (``draft`` | ``review`` | ``publish`` | ``ci``) and narrowed to
    ``--groups`` when given — the same report a client branches on. Exit 1 on any error by the document's own
    rules or by the running level, or on any finding at all with --strict; ``--compat`` exits 1 only on drift."""
    try:
        doc = parse_file(path)
    except MdtyError as exc:
        if json_output:
            _emit_json(_run_json(_parse_failure_report(exc, path, level=level), rendered_html=False))
        else:
            console.print(f"[bold red]parse error[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    source_issues = run_lint(doc)
    rendered = not no_html and html_screen_available()
    screen_skipped = not no_html and not rendered
    render_issues: list[Issue] = []
    if rendered:
        try:
            # A chrome-free fragment on purpose: the standalone page's own
            # script/hx-* wiring is the renderer's, not the document's, and
            # must not drown the data-borne findings.
            fragment = _text(
                default_registry().convert(doc, "html", options=ConvertOptions(standalone=False, htmx=False))
            )
        except MdtyError as exc:
            render_issues = [
                Issue("error", None, None, None, f"html render failed: {exc}", code=Code.RENDER_FAILED.value)
            ]
        else:
            render_issues = lint_html(fragment)

    findings = [*source_issues, *render_issues]
    if compat:
        raise typer.Exit(code=0 if _compare_with_stored(findings, compat) else 1)
    report = report_of(findings, level=level, groups=_groups_of(groups))
    # The document's own verdict (`own_error`), the running level's (`report.ok`) or, with --strict, anything.
    failed = own_error(findings) or not report.ok or (strict and bool(findings))
    if json_output:
        _emit_json(_run_json(report, rendered_html=rendered))
    else:
        _print_lint_report(doc, source_issues, render_issues, rendered=rendered)
        console.print(f"[dim]{report.summary()} at {report.level.value}[/dim]")
        if screen_skipped:
            console.print("[dim]post-render screen skipped: bdutils-docsparse is not installed[/dim]")
    if failed:
        raise typer.Exit(code=1)


#: The label a failure that carries none of its own is reported under — the file did not parse.
_PARSE_FAILED = "mdty.parse.syntax"


def _parse_failure_report(exc: MdtyError, path: str, *, level: Level) -> CheckReport:
    """A parse failure as the same report shape: one finding labelled by the failure's own code.

    The parser's exceptions already carry an ``mdty.*`` label (``mdty.parse.*``, ``mdty.fence.*``,
    ``mdty.limit.*``); a failure without one — a file that could not be read — reports as
    :data:`_PARSE_FAILED`.  The exception's class and the file ride along as params.
    """
    issue = Issue(
        Severity.ERROR.value,
        None,
        None,
        None,
        str(exc),
        line=getattr(exc, "line", None),
        col=getattr(exc, "column", None),
        code=getattr(exc, "code", None) or _PARSE_FAILED,
    )
    report = report_of([issue], level=level)
    finding = report.findings[0]
    return replace(
        report,
        findings=(replace(finding, params={**finding.params, "kind": type(exc).__name__, "file": path}),),
    )


def _run_json(report: CheckReport, *, rendered_html: bool) -> dict[str, object]:
    """The report as the CLI prints it: the shared wire shape plus which passes actually ran.

    ``checked.rendered_html`` is false under ``--no-html`` or when docsparse is missing — the
    difference between "the rendered html was clean" and "the rendered html was never linted". The extra key
    sits outside the report proper: a reader ignores it (``CheckReport.from_jsonable`` is tolerant), so the
    same file still round-trips through ``--compat``.
    """
    return {**report.to_jsonable(), "checked": {"source": True, "rendered_html": rendered_html}}


def _groups_of(groups: str) -> tuple[str, ...] | None:
    """``--groups a,b`` as the report's filter; empty/blank means every group the level runs.

    An unknown group name is a usage error, never a silent no-op — a filter that matches nothing because
    it was misspelt would read as "clean".
    """
    wanted = tuple(part.strip() for part in groups.split(",") if part.strip())
    for group in wanted:
        try:
            Group(group)
        except ValueError as exc:
            known = "|".join(member.value for member in Group)
            raise typer.BadParameter(f"unknown group {group!r} ({known})", param_hint="--groups") from exc
    return wanted or None


def _compare_with_stored(findings: list[Issue], stored_path: str) -> bool:
    """Print the verdict of today's findings against the stored report; True when the artifact may stand.

    The comparison re-grades at the STORED report's level on purpose: the ratchet asks one question — did the
    verdict change since the artifact was recorded? — and that only means anything through the same lens, so
    ``--level`` and ``--groups`` do not affect a ``--compat`` run. ``drift`` is the one status that refuses
    (same versions, different findings); ``recheck`` (a version moved) asks for a deliberate re-record, and an
    unreadable file is a usage error, never a silent pass.
    """
    try:
        stored = CheckReport.from_jsonable(json.loads(Path(stored_path).read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        console.print(f"[bold red]cannot read the stored report[/bold red] {stored_path}: {exc}")
        raise typer.Exit(code=2) from exc
    result = compare(stored, report_of(findings, level=stored.level))
    style = "bold red" if not result.ok else "dim"
    console.print(f"[{style}]{result.summary()}[/{style}]")
    if not result.ok:
        for key in result.added:
            console.print(f"  [bold red]+[/bold red] {key}")
        for key in result.removed:
            console.print(f"  [bold red]-[/bold red] {key}")
    return result.ok


def _declared_version(doc: Document) -> str | None:
    """The first metadata blockquote's declared version (what `validate`'s
    file-start check reads too), or ``None`` when none is declared."""
    for ds in doc.datasets:
        if ds.metadata is not None:
            return ds.metadata.version
    return None


def _print_lint_report(
    doc: Document, source_issues: list[Issue], render_issues: list[Issue], *, rendered: bool
) -> None:
    if not source_issues and (not rendered or not render_issues):
        scope = "source and rendered html" if rendered else "source"
        console.print(f"[bold green]OK[/bold green] — no issues found ({scope}).")
    else:
        _print_issues_block("source", source_issues)
        if rendered:
            _print_issues_block("rendered html (fragment)", render_issues)
    console.print(
        f"[dim]protocol {PROTOCOL_VERSION} · document version {_declared_version(doc) or 'unset'}[/dim]"
    )


def _print_issues_block(title: str, issues: list[Issue]) -> None:
    if not issues:
        console.print(f"[bold]{title}[/bold] — clean")
        return
    console.print(f"[bold]{title}[/bold] — {len(issues)} issue(s)")
    for issue in issues:
        severity = (
            "[bold red]error[/bold red]"
            if issue.severity == "error"
            else "[bold yellow]warning[/bold yellow]"
        )
        code = f"[dim]{issue.code}[/dim] " if issue.code else ""
        where = f" [dim]— line {issue.line}[/dim]" if issue.line else ""
        console.print(f"  {severity} {code}{issue.message}{where}")


# ── convert ────────────────────────────────────────────────────────────────


@app.command()
@clean_errors
def convert(
    path: str = typer.Argument(..., help="Path to a TMD file"),
    to: str = typer.Option(
        ..., "--to", "-t", help="Conversion target (json|csv|md|html|reveal|…) — see `mdty plugins list`"
    ),
    out: str | None = typer.Option(None, "--out", "-o", help="Write to this file instead of stdout"),
    title: str | None = typer.Option(None, "--title", help="Override the document title (html, md)"),
    theme: str | None = typer.Option(
        None, "--theme", help="Theme id to render with (default|contrast|…) — see `mdty themes list`"
    ),
    scheme: str = typer.Option(
        "auto", "--scheme", help="Colour scheme: auto (prefers-color-scheme) | light | dark"
    ),
    layout: str | None = typer.Option(
        None, "--layout", help="Page layout (narrow|wide|full|grid|flex|…) — see `mdty layouts list`"
    ),
    htmx: bool = typer.Option(
        True, "--htmx/--no-htmx", help="Elect the html target for htmx (runtime + hx-* wiring)"
    ),
    standalone: bool = typer.Option(
        True, "--standalone/--fragment", help="Emit a whole page, or only the content fragment"
    ),
    avatar_network: bool = typer.Option(
        True,
        "--avatar-network/--no-avatar-network",
        help="Let @ui.avatar reference remote images (Gravatar, favicon, DiceBear); off = offline initials only",
    ),
    keep_types: bool = typer.Option(
        False,
        "--keep-types",
        help='The md target: write each column\'s typed header (name: type "Label") instead of its label, '
        "so the Markdown keeps the schema",
    ),
    untrusted: bool = typer.Option(
        False,
        "--untrusted",
        help="Render a document nobody vouches for: no embed is inlined, no script or remote runtime "
        "is emitted, the page carries a restrictive CSP and the untrusted limits apply",
    ),
) -> None:
    """Convert a TMD file with a plugin-provided converter."""
    doc = parse_file(path)
    options = ConvertOptions(
        title=title,
        theme=theme,
        scheme=scheme,
        layout=layout,
        htmx=htmx,
        avatar_network=avatar_network,
        standalone=standalone,
        keep_types=keep_types,
        untrusted=untrusted,
    )
    payload = default_registry().convert(doc, to, options=options)
    # docsparse's plugin may return bytes (pdf/docx/xlsx — §10.12); everything else is text.
    if out:
        if isinstance(payload, bytes):
            Path(out).write_bytes(payload)
        else:
            Path(out).write_text(payload, encoding="utf-8")
        console.print(f"[green]wrote[/green] {out} ({_size_label(payload)})")
    elif isinstance(payload, bytes):
        sys.stdout.buffer.write(payload)
    else:
        sys.stdout.write(payload)


def _text(payload: str | bytes) -> str:
    """Text targets always return ``str``; this keeps the type honest."""
    return payload if isinstance(payload, str) else payload.decode("utf-8", errors="replace")


def _size_label(payload: str | bytes) -> str:
    """Human size for the ``wrote …`` line (text counts its UTF-8 bytes)."""
    size = len(payload.encode("utf-8")) if isinstance(payload, str) else len(payload)
    if size < BYTES_PER_KIB:
        return f"{size} B"
    if size < BYTES_PER_MIB:
        return f"{size / BYTES_PER_KIB:.1f} kB"
    return f"{size / BYTES_PER_MIB:.1f} MB"


# ── to-json ────────────────────────────────────────────────────────────────


@app.command()
@clean_errors
def to_json(
    path: str = typer.Argument(..., help="Path to a TMD file"),
) -> None:
    """Emit the parsed document as JSON (sentinels as string names)."""
    sys.stdout.write(_text(default_registry().convert(parse_file(path), "json")))


# ── to-csv ─────────────────────────────────────────────────────────────────


@app.command()
@clean_errors
def to_csv(
    path: str = typer.Argument(..., help="Path to a TMD file"),
) -> None:
    """Flatten each dataset to CSV (dot-path columns become separate columns)."""
    sys.stdout.write(_text(default_registry().convert(parse_file(path), "csv")))


# ── info ───────────────────────────────────────────────────────────────────


@app.command()
@clean_errors
def info(
    path: str = typer.Argument(..., help="Path to a TMD file"),
) -> None:
    """List datasets, columns, types, and row counts."""
    doc = parse_file(path)
    for ds in doc.datasets:
        console.print(f"[bold cyan]{ds.name}[/bold cyan] — {len(ds.rows)} rows")
        for col in ds.columns:
            origin = f" [dim]({col.origin})[/dim]" if col.origin else ""
            annotated = f"  [dim]{_annotations_label(col.annotations)}[/dim]" if col.annotations else ""
            console.print(f"  {col.name}: {_type_label(col)}{origin}{annotated}")


# ── concepts ───────────────────────────────────────────────────────────────


@concepts_app.command("tree")
@clean_errors
def concepts_tree(
    domain: str | None = typer.Option(
        None, "--domain", "-d", help="Restrict to one domain (core|html|css|ui|ux)"
    ),
) -> None:
    """Print the concept taxonomy as a tree."""
    taxonomy = _registry_or_exit().taxonomy
    for depth, concept in taxonomy.walk(domain=domain):
        provider = taxonomy.provider(concept.id) or "-"
        console.print(f"{'  ' * depth}[bold]{concept.id}[/bold]  {concept.title} [dim]({provider})[/dim]")


@concepts_app.command("search")
@clean_errors
def concepts_search(
    term: str = typer.Argument("", help="Substring of id/title/summary"),
    domain: str | None = typer.Option(None, "--domain", "-d", help="Restrict to one domain"),
    status: str | None = typer.Option(None, "--status", "-s", help="stable|experimental|deprecated"),
) -> None:
    """Search the taxonomy by substring, domain and/or status."""
    if status is not None and status not in _STATUS_VALUES:
        console.print(f"[bold red]invalid status[/bold red] {status!r} — one of {', '.join(_STATUS_VALUES)}")
        raise typer.Exit(code=2)
    by_status = ConceptStatus(status) if status is not None else None
    taxonomy = _registry_or_exit().taxonomy
    found = taxonomy.search(term, domain=domain, status=by_status)
    for concept in found:
        provider = taxonomy.provider(concept.id) or "-"
        console.print(f"[bold]{concept.id}[/bold] — {concept.title} [dim]({provider})[/dim]")
    console.print(f"[dim]{len(found)} concept(s)[/dim]")


@concepts_app.command("show")
@clean_errors
def concepts_show(concept_id: str = typer.Argument(..., help="Concept id, e.g. ui.check")) -> None:
    """Show one concept in full: summary, provider, arguments, tree edges."""
    taxonomy = _registry_or_exit().taxonomy
    concept = taxonomy.get(concept_id)
    if concept is None:
        console.print(
            f"[bold red]unknown concept[/bold red] {concept_id!r} — try `mdty concepts search {concept_id}"
        )
        raise typer.Exit(code=1)
    console.print(f"[bold]{concept.id}[/bold] — {concept.title}")
    console.print(f"  {concept.summary}")
    console.print(
        f"  domain={concept.domain} status={concept.status.value} since={concept.since} "
        f"provider={taxonomy.provider(concept.id) or '-'}"
    )
    for param in concept.params:
        required = "required" if param.required else "optional"
        choices = f" choices={'|'.join(param.choices)}" if param.choices else ""
        console.print(f"  arg {param.name}: {param.kind.value} ({required}){choices} — {param.summary}")
    if concept.parents:
        console.print(f"  parents: {', '.join(concept.parents)}")
    children = taxonomy.children(concept.id)
    if children:
        console.print(f"  children: {', '.join(c.id for c in children)}")
    if concept.see_also:
        console.print(f"  see also: {', '.join(concept.see_also)}")


# ── syntaxes ───────────────────────────────────────────────────────────────


@syntaxes_app.command("list")
@clean_errors
def syntaxes_list() -> None:
    """List every declared syntax: id, MIME, kind, extensions, converter."""
    registry = _registry_or_exit()
    table = Table(show_header=True, header_style="bold magenta")
    for heading in ("syntax", "mime", "kind", "extensions", "converter", "provider"):
        table.add_column(heading)
    for syntax in registry.syntaxes():
        table.add_row(
            syntax.id,
            syntax.mime,
            syntax.kind.value,
            " ".join(syntax.extensions) or "-",
            "yes" if syntax.id in registry.targets() else "-",
            registry.syntax_provider(syntax.id) or "-",
        )
    console.print(table)


@syntaxes_app.command("show")
@clean_errors
def syntaxes_show(
    token: str = typer.Argument(..., help="Syntax id, extension (.md) or MIME type (text/markdown)"),
) -> None:
    """Show one syntax — resolved by id, extension or MIME."""
    registry = _registry_or_exit()
    syntax = registry.syntax(token)
    if syntax is None:
        console.print(f"[bold red]unknown syntax[/bold red] {token!r} — try `mdty syntaxes list`")
        raise typer.Exit(code=1)
    console.print(f"[bold]{syntax.id}[/bold] — {syntax.summary}")
    console.print(
        f"  mime={syntax.mime} kind={syntax.kind.value} extensions={', '.join(syntax.extensions) or '-'}"
    )
    console.print(
        f"  provider={registry.syntax_provider(syntax.id) or '-'} "
        f"converter={'yes' if syntax.id in registry.targets() else 'no (declare one via a plugin)'}"
    )
    if syntax.dsl:
        console.print(f"  dsl: {syntax.dsl}")


# ── blocks ─────────────────────────────────────────────────────────────────


@blocks_app.command("list")
@clean_errors
def blocks_list() -> None:
    """List every declared block type: properties (* = required), renderers."""
    registry = _registry_or_exit()
    table = Table(show_header=True, header_style="bold magenta")
    for heading in ("block", "title", "properties", "renders", "provider"):
        table.add_column(heading)
    for block in registry.blocks():
        properties = ", ".join(f"{p.name}{'*' if p.required else ''}" for p in block.properties) or "-"
        table.add_row(
            block.id,
            block.title,
            properties,
            ", ".join(sorted(block.renderers)) or "-",
            registry.block_provider(block.id) or "-",
        )
    console.print(table)


@blocks_app.command("show")
@clean_errors
def blocks_show(block_id: str = typer.Argument(..., help="Block id, e.g. timeline")) -> None:
    """Show one block type in full: DSL, properties, renderers."""
    registry = _registry_or_exit()
    block = registry.block(block_id)
    if block is None:
        known = ", ".join(b.id for b in registry.blocks()) or "none"
        console.print(f"[bold red]unknown block[/bold red] {block_id!r} (known: {known})")
        raise typer.Exit(code=1)
    console.print(f"[bold]{block.id}[/bold] — {block.title}")
    console.print(f"  {block.summary}")
    if block.dsl:
        console.print(f"  dsl: {block.dsl}")
    console.print(f"  provider={registry.block_provider(block.id) or '-'}")
    for param in block.properties:
        required = "required" if param.required else "optional"
        choices = f" choices={'|'.join(param.choices)}" if param.choices else ""
        console.print(f"  property {param.name}: {param.kind.value} ({required}){choices} — {param.summary}")
    for target in sorted(block.renderers):
        console.print(f"  renders in target {target!r}")


# ── kinds ──────────────────────────────────────────────────────────────────


@kinds_app.command("list")
@clean_errors
def kinds_list() -> None:
    """List every declared document kind: its version, required metadata and sections."""
    registry = _registry_or_exit()
    table = Table(show_header=True, header_style="bold magenta")
    for heading in ("kind", "version", "meta", "sections", "provider"):
        table.add_column(heading)
    for kind in registry.kinds():
        table.add_row(
            kind.id,
            str(kind.version),
            ", ".join(f"{p.name}{'*' if p.required else ''}" for p in kind.meta) or "-",
            ", ".join(f"{s.name}{'*' if s.required else ''}" for s in kind.sections) or "-",
            registry.kind_provider(kind.id) or "-",
        )
    console.print(table)


@kinds_app.command("show")
@clean_errors
def kinds_show(
    kind_id: str = typer.Argument(..., help="Kind id, e.g. generic"),
    path: str | None = typer.Argument(
        None, help="A document to report the kind it actually declares (its version and findings)"
    ),
) -> None:
    """Show one declared kind in full — its metadata keys and its sections."""
    registry = _registry_or_exit()
    kind = registry.kind(kind_id)
    if kind is None:
        known = ", ".join(k.id for k in registry.kinds()) or "none"
        console.print(f"[bold red]unknown kind[/bold red] {kind_id!r} (known: {known})")
        raise typer.Exit(code=1)
    console.print(f"[bold]{kind.id}[/bold] — {kind.title} [dim]v{kind.version}[/dim]")
    console.print(f"  {kind.summary}")
    console.print(
        f"  provider={registry.kind_provider(kind.id) or '-'} "
        f"extra sections={'allowed' if kind.extra_sections else 'no'} "
        f"themeable={kind.themeable} includes={kind.includes}"
    )
    for param in kind.meta:
        required = "required" if param.required else "optional"
        choices = f" choices={'|'.join(param.choices)}" if param.choices else ""
        console.print(f"  meta {param.name}: {param.kind.value} ({required}){choices} — {param.summary}")
    for spec in kind.sections:
        bounds = f" rows={spec.rows[0]}.." + ("" if spec.rows[1] is None else str(spec.rows[1]))
        console.print(f"  section {spec.name}{'*' if spec.required else ''}: {spec.shape.value}{bounds}")
        if spec.header:
            console.print(f"    {spec.header}")
        if spec.blocks:
            console.print(f"    blocks: {', '.join(spec.blocks)}")
    if kind.targets:
        console.print(f"  targets: {', '.join(kind.targets)}")
    if path is not None:
        doc = parse_file(path)
        declared = document_kind(doc)
        version = document_kind_version(doc)
        shown = f"{declared!r}" + (f" v{version}" if version is not None else "")
        console.print(f"  {path}: declares kind={shown}")
        for issue in check_kind(doc, kind):
            console.print(f"    [yellow]{issue.severity}[/yellow] {issue.code}: {issue.message}")


@kinds_app.command("schema")
@clean_errors
def kinds_schema(
    kind_id: str = typer.Argument(..., help="Kind id, e.g. generic"),
    to: str = typer.Option(
        "mdty", "--to", help="Output syntax — only 'mdty' (the canonical text a kind's document starts from)"
    ),
) -> None:
    """Print a skeleton document for a kind: its metadata block, sections and typed headers."""
    if to != "mdty":
        console.print(f"[bold red]unsupported schema target[/bold red] {to!r} — only 'mdty'")
        raise typer.Exit(code=2)
    registry = _registry_or_exit()
    kind = registry.kind(kind_id)
    if kind is None:
        known = ", ".join(k.id for k in registry.kinds()) or "none"
        console.print(f"[bold red]unknown kind[/bold red] {kind_id!r} (known: {known})")
        raise typer.Exit(code=1)
    sys.stdout.write(kind_skeleton(kind))


# ── templates ──────────────────────────────────────────────────────────────


def _type_label(col: Column) -> str:
    """One-line type expression for CLI listings (scalar + modifiers + label)."""
    spec = col.type_spec
    if spec.embed is not None:
        scalar = (
            f"embed({spec.embed.syntax}, encoding={spec.embed.encoding}, "
            f"compression={spec.embed.compression})"
        )
    else:
        scalar = spec.scalar.value if spec.scalar else "object"
    label = scalar + ("?" if spec.optional else "") + ("[]" if spec.array else "")
    rest: list[str] = []
    if spec.enum:
        rest.append(f"enum({'|'.join(spec.enum)})")
    if spec.range is not None:
        rest.append(f"[{spec.range[0]:g}..{spec.range[1]:g}]")
    if spec.regex is not None:
        rest.append(f"[{spec.regex}]")
    if spec.fk:
        rest.append(f"-> {spec.fk[0]}.{spec.fk[1]}")
    if rest:
        label += " " + " ".join(rest)
    if spec.description:
        label += f' "{spec.description}"'
    return label


@templates_app.command("list")
@clean_errors
def templates_list(
    path: str = typer.Argument(..., help="Path to a TMD file"),
) -> None:
    """List the templates a document declares and which datasets extend them."""
    doc = parse_file(path)
    used_by: dict[str, list[str]] = {}
    for ds in doc.datasets:
        if ds.metadata is not None and ds.metadata.template:
            used_by.setdefault(ds.metadata.template, []).append(ds.name)
    table = Table(show_header=True, header_style="bold magenta")
    for heading in ("template", "extends", "merge", "columns", "extended by"):
        table.add_column(heading)
    for template in doc.templates.values():
        table.add_row(
            template.name,
            template.extends or "-",
            template.merge,
            str(len(template.columns)),
            ", ".join(used_by.get(template.name, [])) or "-",
        )
    console.print(table)
    for note in doc.template_notes:
        severity = "[bold red]error[/bold red]" if note.severity == "error" else "[yellow]warning[/yellow]"
        console.print(f"{severity} {note.message}")


@templates_app.command("show")
@clean_errors
def templates_show(
    path: str = typer.Argument(..., help="Path to a TMD file"),
    name: str = typer.Argument(..., help="Template name"),
) -> None:
    """Show one template: its effective columns, annotations and merge policy."""
    doc = parse_file(path)
    template = doc.templates.get(name)
    if template is None:
        known = ", ".join(doc.templates) or "none"
        console.print(f"[bold red]unknown template[/bold red] {name!r} (declared: {known})")
        raise typer.Exit(code=1)
    console.print(
        f"[bold]{template.name}[/bold] — line {template.line} · merge={template.merge} · "
        f"extends={template.extends or '-'}"
    )
    for col in template.columns:
        origin = f" [dim]({col.origin})[/dim]" if col.origin else ""
        console.print(f"  {col.name}: {_type_label(col)}{origin}")
    for annotation in template.annotations:
        console.print(f"  [dim]{annotation}[/dim]")


# ── plugins ────────────────────────────────────────────────────────────────


def _registry_or_exit() -> PluginRegistry:
    try:
        return default_registry()
    except (ValueError, RuntimeError) as exc:
        console.print(f"[bold red]Plugin registry error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc


@plugins_app.command("list")
@clean_errors
def plugins_list() -> None:
    """List installed plugins and what each contributes."""
    registry = _registry_or_exit()
    table = Table(show_header=True, header_style="bold magenta")
    for heading in ("plugin", "title", "concepts", "syntaxes", "blocks", "protocol", "targets"):
        table.add_column(heading)
    for plugin in registry.plugins():
        table.add_row(
            plugin.info.id,
            plugin.info.title,
            str(len(getattr(plugin, "concepts", ()))),
            str(len(getattr(plugin, "syntaxes", ()))),
            str(len(getattr(plugin, "blocks", ()))),
            str(plugin.info.support),
            ", ".join(sorted(plugin.converters)) or "-",
        )
    console.print(table)
    console.print(
        f"[dim]{len(registry.taxonomy)} concepts · {len(registry.syntaxes())} syntaxes · "
        f"{len(registry.blocks())} blocks · {len(registry.kinds())} kinds · "
        f"{len(registry.themes())} themes · "
        f"{len(registry.icons())} icons · {len(registry.emojis())} emoji · "
        f"converters: {', '.join(sorted(registry.targets()))}[/dim]"
    )
    for problem in registry.problems():
        console.print(f"[yellow]registry warning:[/yellow] {problem}")


@plugins_app.command("info")
@clean_errors
def plugins_info(plugin_id: str = typer.Argument(..., help="Plugin id, e.g. mdty.web")) -> None:
    """Show one plugin: identity, concept domains and converters."""
    registry = _registry_or_exit()
    plugin = registry.get(plugin_id)
    if plugin is None:
        known = ", ".join(p.info.id for p in registry.plugins()) or "none"
        console.print(f"[bold red]unknown plugin[/bold red] {plugin_id!r} (known: {known})")
        raise typer.Exit(code=1)
    console.print(f"[bold]{plugin.info.id}[/bold] — {plugin.info.title} v{plugin.info.version}")
    console.print(f"  {plugin.info.summary}")
    console.print(f"  protocol support: {plugin.info.support} (this build implements {PROTOCOL_VERSION})")
    domains = sorted({c.domain for c in plugin.concepts})
    console.print(f"  concepts: {len(plugin.concepts)} ({', '.join(domains) or '-'})")
    resources = (
        ("themes", getattr(plugin, "themes", ())),
        ("layouts", getattr(plugin, "layouts", ())),
        ("icons", getattr(plugin, "icons", ())),
        ("emoji", getattr(plugin, "emojis", ())),
        ("avatar providers", getattr(plugin, "avatar_providers", ())),
        ("avatar kinds", getattr(plugin, "avatar_kinds", ())),
    )
    for label, entries in (*resources, ("kinds", getattr(plugin, "kinds", ()))):
        if entries:
            console.print(f"  {label}: {len(entries)}")
    for target, converter in sorted(plugin.converters.items()):
        console.print(f"  target {target!r} → {getattr(converter, '__name__', converter)}")


# ── presentation resources (§10.7) ─────────────────────────────────────────


themes_app = typer.Typer(help="Themes: the colour schemes documents render with")
app.add_typer(themes_app, name="themes")
layouts_app = typer.Typer(help="Layouts: page/section widths and arrangements")
app.add_typer(layouts_app, name="layouts")
icons_app = typer.Typer(help="Icons: the vector glyphs providers declare")
app.add_typer(icons_app, name="icons")
avatars_app = typer.Typer(help="Avatars: providers, entity kinds, and what a row resolves to")
app.add_typer(avatars_app, name="avatars")
emojis_app = typer.Typer(help="Emoji: the shortcodes providers declare")
app.add_typer(emojis_app, name="emojis")


@layouts_app.command("list")
@clean_errors
def layouts_list() -> None:
    """List provided layouts (id, title, provider) — `narrow` is the default."""
    registry = _registry_or_exit()
    table = Table(show_header=True, header_style="bold magenta")
    for heading in ("layout", "title", "summary", "provider"):
        table.add_column(heading)
    for layout in registry.layouts():
        table.add_row(layout.id, layout.title, layout.summary, registry.layout_provider(layout.id) or "-")
    console.print(table)


@layouts_app.command("show")
@clean_errors
def layouts_show(
    layout_id: str = typer.Argument(..., help="Layout id, e.g. grid"),
) -> None:
    """Show one layout's container CSS (what a provider contributes)."""
    registry = _registry_or_exit()
    layout = registry.layout(layout_id)
    if layout is None:
        known = ", ".join(item.id for item in registry.layouts()) or "none"
        console.print(f"[bold red]unknown layout[/bold red] {layout_id!r} (known: {known})")
        raise typer.Exit(code=1)
    console.print(f"[bold]{layout.id}[/bold] — {layout.title}")
    if layout.summary:
        console.print(f"  {layout.summary}")
    console.print(f"  .mdty-layout-{layout.id}{{{layout.css}}}")


@themes_app.command("list")
@clean_errors
def themes_list() -> None:
    """List provided themes and the schemes (light/dark) each one carries."""
    registry = _registry_or_exit()
    table = Table(show_header=True, header_style="bold magenta")
    for heading in ("theme", "title", "schemes", "provider"):
        table.add_column(heading)
    for theme in registry.themes():
        schemes = "light" + ("+dark" if theme.dark is not None else "")
        table.add_row(theme.id, theme.title, schemes, registry.theme_provider(theme.id) or "-")
    console.print(table)


@themes_app.command("show")
@clean_errors
def themes_show(theme_id: str = typer.Argument(..., help="Theme id, e.g. default")) -> None:
    """Show a theme's colour tokens, scheme by scheme."""
    registry = _registry_or_exit()
    theme = registry.theme(theme_id)
    if theme is None:
        known = ", ".join(t.id for t in registry.themes()) or "none"
        console.print(f"[bold red]unknown theme[/bold red] {theme_id!r} (known: {known})")
        raise typer.Exit(code=1)
    console.print(f"[bold]{theme.id}[/bold] — {theme.title}")
    if theme.summary:
        console.print(f"  {theme.summary}")
    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("token")
    for scheme in (theme.light, theme.dark):
        if scheme is not None:
            table.add_column(scheme.kind.value)
    for token in COLOR_TOKENS:
        cells = []
        for scheme in (theme.light, theme.dark):
            if scheme is not None:
                cells.append(scheme.token(token) or "-")
        table.add_row(token, *cells)
    console.print(table)


@icons_app.command("list")
@clean_errors
def icons_list(search: str | None = typer.Option(None, "--search", "-s", help="Filter by name")) -> None:
    """List icons (name, title, provider) — optionally filtered by name."""
    registry = _registry_or_exit()
    needle = (search or "").lower()
    table = Table(show_header=True, header_style="bold magenta")
    for heading in ("icon", "title", "glyph"):
        table.add_column(heading)
    for icon in registry.icons():
        if needle and needle not in icon.name:
            continue
        table.add_row(icon.name, icon.title, f"(svg {len(icon.svg)} B)")
    console.print(table)


@avatars_app.command("list")
@clean_errors
def avatars_list() -> None:
    """List avatar providers (id, whether it references a remote image, plugin) and the entity kinds."""
    registry = _registry_or_exit()
    providers = Table(show_header=True, header_style="bold magenta", title="providers (default chain order)")
    for heading in ("provider", "remote", "plugin", "summary"):
        providers.add_column(heading)
    ordered = [registry.avatar_provider(pid) for pid in DEFAULT_AVATAR_CHAIN]
    extras = [p for p in registry.avatar_providers() if p.id not in DEFAULT_AVATAR_CHAIN]
    for provider in [p for p in ordered if p is not None] + extras:
        providers.add_row(
            provider.id,
            "yes" if provider.network else "no",
            registry.avatar_provider_owner(provider.id) or "-",
            provider.summary,
        )
    console.print(providers)
    kinds = Table(show_header=True, header_style="bold magenta", title="entity kinds")
    for heading in ("kind", "dicebear collection", "frame"):
        kinds.add_column(heading)
    for kind in registry.avatar_kinds():
        kinds.add_row(kind.id, kind.collection, kind.shape)
    console.print(kinds)


@avatars_app.command("resolve")
@clean_errors
def avatars_resolve(
    name: str = typer.Argument(..., help="The entity's display label"),
    kind: str = typer.Option("user", "--kind", "-k", help="Entity kind (see `avatars list`)"),
    src: str = typer.Option("", "--src", help="Explicit image URL or data: URI"),
    gravatar_hash: str = typer.Option("", "--hash", help="MD5 hex of the contact's email (Gravatar)"),
    domain: str = typer.Option("", "--domain", help="Organization domain or URL (favicon / logo)"),
    chain: str = typer.Option("", "--providers", help="Provider ids joined by + or commas, best first"),
    offline: bool = typer.Option(False, "--offline", help="Only self-contained (data:) avatars"),
) -> None:
    """Show the avatars a row resolves to, best first (no network — URLs are built, not fetched)."""
    registry = _registry_or_exit()
    request = AvatarRequest(
        name=name, kind=kind, src=src, gravatar_hash=gravatar_hash, domain=domain, offline=offline
    )
    ids = [p.strip() for p in re.split(r"[+,]", chain) if p.strip()] or None
    avatars = registry.resources().avatars(request, ids)
    if not avatars:
        console.print("[yellow]no provider resolved an avatar (the chain is empty)[/yellow]")
        raise typer.Exit(code=1)
    for avatar in avatars:
        shown = avatar.url if len(avatar.url) <= _URL_SHOWN_CHARS else avatar.url[:_ELLIPSIS_KEEP] + "…"
        console.print(
            f"[bold]{avatar.provider}[/bold]  {'remote' if avatar.network else 'self-contained'}  {shown}"
        )


@emojis_app.command("list")
@clean_errors
def emojis_list(
    search: str | None = typer.Option(None, "--search", "-s", help="Filter by shortcode"),
) -> None:
    """List emoji shortcodes (glyph, title, aliases) — optionally filtered."""
    registry = _registry_or_exit()
    needle = (search or "").lower()
    table = Table(show_header=True, header_style="bold magenta")
    for heading in ("shortcode", "glyph", "title", "aliases"):
        table.add_column(heading)
    for emoji in registry.emojis():
        if needle and needle not in emoji.name and not any(needle in a for a in emoji.aliases):
            continue
        table.add_row(emoji.name, emoji.char, emoji.title, ", ".join(emoji.aliases) or "-")
    console.print(table)


if __name__ == "__main__":
    app()
