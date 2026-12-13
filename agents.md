# Agent guide — mdtyparse

> **Core rules** (full set: [bdutils root agents.md](../bdutils/agents.md)): data/
> artifacts under `~/.bdutils/<tenant>/` via `corezero.paths.tenant_root`;
> one env-prefixed `pydantic-settings` class, every field defaulted (no
> magic values); `<domain>.*` loggers; one base exception + clean CLI
> boundary (no raw tracebacks); default suite hermetic and lean (the
> `suite-under-5s` hook holds it to this repo's instruction budget; no test
> touches a real database — heavier hermetic tests sit behind `pytest -m slow`); ruff/ty scope
> `src/` only; commit here (this repository is its own; bdutils consumes it as
> a path dependency at `../mdty`); async-native, Python 3.15.

## Identity

`mdty` repository (checked out beside the `bdutils` checkout, `../mdty` from
it) — Typed Markdown (TMD) v1.0 reference
implementation for `.mdty` / `.mdtyped` files: parser, validator, canonical
writer and a plugin registry with converters (`json`, `csv`, `md`, `mdty`,
`html`, `reveal`; `pdf`/`docx`/`xlsx` through docsparse's entry-point plugin).
Package `bdutils_mdtyparse`, console script `mdty`. A local file format: no
network, no database, nothing org-scoped. Its one bdutils consumer today is the
backoffice design package (declared in the app's `pyproject.toml`), which reads
and writes documents with the library's own model (`Document`/`Dataset`/`Embed`,
`write_document`, `Issue`) since MD-P6 deleted the `design/mdty_adapter.py`
facade; the mdty core-primitive plan
(`docs/plans/2026-10-05-mdty-core-primitive.md`) adds more.

`SPEC.md` is **normative** — where the implementation and the spec disagree,
the spec wins and the implementation has a bug. `ARCHITECTURE.md` holds the
module map, contracts, invariants, output pins and known gaps; `README.md` the
CLI/library/presentation guide; `CHANGELOG.md` the phase history;
`examples/README.md` the catalog; `.setup/README.md` the demo helpers.

## Toolchain

- Python >=3.15, a standalone uv project (`uv sync` here; the bdutils libs are
  path sources into the sibling `bdutils` checkout). Deps:
  `bdutils-corezero` (paths/settings/logging), `bdutils-identityzero`
  (`slug_key` for html anchors), `typer` + `rich`, `pydantic-settings` (config
  only), `email-validator` (the `email` scalar), `loguru`. `language/` imports
  only stdlib + `email_validator`. docsparse is an optional peer — its document targets arrive as a plugin
  through the entry-point group, and `lint_html` imports its screen lazily — never a declared dependency.
- Settings: `MdtySettings` (`config.py`, prefix `MDTY_`: `MDTY_LOG_LEVEL`,
  `MDTY_LOGS_DIR`); home `~/.bdutils/mdtyparse` via `tenant_root`; `setup.sh`
  creates `logs/` + `config/.env.example`. The `mdty` callback configures
  logging: global `--verbose` = DEBUG, rotating DEBUG file `mdtyparse.log`.
- ruff + ty over `src/` only (tests excluded), in `pyproject.toml` — no
  standalone ruff.toml/ty.toml (they shadow it). ty promotes
  possibly-missing-attribute, possibly-unresolved-reference and
  unused-ignore-comment to errors.
- Tests: pytest, `-m 'not integration and not slow'` by default, `asyncio_mode=auto` (no async
  code). The default lane is hermetic — no database, Docker or network;
  `tests/conftest.py` points `MDTY_LOGS_DIR` at a tmp dir and clears the
  memoised settings. docsparse's document targets arrive as an entry-point plugin
  (`bdutils_docsparse.mdty_plugin`, group `bdutils_mdtyparse.plugins`) — this package never imports docsparse;
  the one thing that does is `lint_html`, guarded by `html_screen_available()`. Hooks: ruff, bandit, `bump-version`
  (auto-increments the `-N` in `pyproject.toml`), `suite-under-5s`.

## Commands

```bash
uv run pytest -q                  # default lane, incl. the examples/ contract sweep
uv run pytest -m slow             # the one real docsparse render
uv run ruff check src && uv run ruff format --check src && uv run ty check
uv run mdty validate examples/basics/first-table.mdty   # ONE file per call — no shell globs
python .setup/scripts/rebuild.py  # regenerate git-ignored examples/_demo/ (every example × target)
.setup/serve-demo.sh              # build if missing, serve 127.0.0.1:8798 (relative links + htmx need a server)
```

CLI: `convert` (`--to` id|extension|MIME, `--out`, `--theme/--scheme/--layout`,
`--htmx/--no-htmx`, `--standalone/--fragment`, `--avatar-network/--no-avatar-network`), `parse`, `validate` (exit 1 on
errors; `--json` adds line/col, `--kind` checks a shape it does not declare), `to-json`, `to-csv`, `info`,
`version`, `expand` (includes through a `Resolver`, §10.15), `format` (canonical text, `--check`), and the registry groups `concepts`, `syntaxes`, `blocks`, `kinds` (`list`/`show`/`schema` —
the declared document shapes, §10.14), `templates` (take a file), `plugins`,
`themes`, `layouts`, `icons`, `emojis`, `avatars` (`list`/`resolve`). `clean_errors` prints one red line +
exit 1 for any `MdtyError`.

## Conventions

- **Avatars** (SPEC §10.7, `plugins/std/avatars.py`, pack `mdty.avatars` — its own pack so the web pack's protocol pin stays):
  `@ui.avatar(kind, src, hash, domain, seed, providers=a+b)` resolves per row through providers (`AvatarProvider`: pure URL
  builders, `network` flag) ending always on offline initials; `@ui.hidden` hides helper columns. Rules that must not regress:
  **a row's own `src` is a CSS background, never an `<object>`** (an object runs an attacker SVG's script); untrusted or
  `avatar_network=False` renders make no third-party request; the Gravatar input is a precomputed MD5 hash column, never an
  email; tests use a registry built from `STD_PLUGINS`, not the process-global one.

- Tests are tiered (unit default; integration/slow behind markers; see corezero testing/tiers.py). Here `integration` = the in-process CLI app (`tests/test_cli.py`, the `mdty_cli` fixture) and the real docsparse import; the default lane never imports `cli.app`.
- **Layers, one direction** — `language/` ← `vocabulary/` ← `plugins/` ←
  `plugins/std/`; `cli/` and `tools/` are leaves; root modules
  (`__init__`, `validate`, `lint`, `report`, `exceptions`, `protocol`,
  `config`, `logging_config`) are the façade/platform — list a new top-level
  module in
  `ROOT_MODULES` (`tests/test_architecture.py`). That test enforces only that
  and the `plugins/core.py` size ceiling; its direction checks cannot fail
  (ARCHITECTURE.md *Layering*), so direction is a review rule.
- **Everything is a plugin; core stays minimal** — core = lexer/parser/types/
  values/models + the `@` annotation + the `embed`/`template` fences;
  `plugins/core.py` is the protocol minimum (`mdty` syntax, writer, `core.*`);
  the rest is `plugins/std/`, registered through the API a
  third party uses. A new target = declare its syntax and register its
  converter together; ids are unique, `embed`/`template` are reserved, a block
  id may not equal a syntax id.
- **Error model (§14.1)** — parsing raises `MdtyParseError`/`MdtyTypeError`;
  `validate()` returns `Issue`s (false claim about the data = error, gap in
  the extension surface = warning — including a presentation binding whose
  named column cannot serve it, `mdty.binding.column_type`) and must never
  raise; renderers degrade
  (timeline → note) and raise `MdtyConversionError` only for malformed
  bindings or when no output can be produced. Positions are additive:
  parse errors carry `line`/`column`, `Issue` carries `line`/`col` (all
  optional, never in a message or in `to_jsonable`).
- **Codes and reports (§14.9)** — a code is `mdty.<area>.<name>` and never changes meaning once published:
  `Code` (validate + document checks), `SecurityCode` (lint's source rules), `Code.RENDER_FAILED`, and the open
  `mdty.limit.*` family. Group + per-level severity live once in the shared checks manifest (`checkszero`); a new
  code must be declared there and listed in SPEC §14.9 — `tests/test_codes.py` fails otherwise. `report.py` is the
  one place `Issue`s become a `CheckReport`; `mdty lint` grades it (`--level`), narrows it (`--groups`), prints it
  (`--json`) and diffs it against a stored artifact (`--compat`, drift only).
- **Sentinels** are singletons compared with `is`, never `None`; `null` →
  `None`, empty cell → `MISSING`; defaults apply only to `MISSING`.
- **Round trip** — the writer is canonical (§9.1); assert
  `to_jsonable(parse(write_document(d))) == to_jsonable(d)` plus a
  byte-identical second write, never dataclass `==` (source `line` fields
  differ). Comments are dropped.
- **Style through tokens** — html emits the protocol colour tokens
  (`COLOR_TOKENS`) as `--mdty-<token>` and references only `var(--mdty-…)`;
  `var()` resolves only in CSS declarations, so SVG uses
  `style="fill:var(--mdty-accent)"`, never `fill="var(…)"`. Glyphs are resolved
  by name, never hardcoded; unknown names degrade and warn.
- **Pinned runtimes** — htmx 2.x (`html_render.py`) and reveal.js (`reveal.py`),
  both with SRI. Bumping = recompute the sha384 and re-check a rendered page in
  a browser (a wrong hash fails closed, silently); htmx 4 is a migration, not a
  bump (ARCHITECTURE.md *Output assets and pins*).
- **Examples are a contract** — every `examples/**/*.mdty` parses, validates
  warning-free and renders every text target; `tests/test_examples.py` also
  demands a gallery card and an `examples/README.md` row per example. Docs drift
  is checked by hand: a new block, target, layout or CLI flag updates SPEC.md
  §10.x, the README CLI block and `examples/README.md` in the same commit.

## Status

Active; reference implementation complete for protocol 1.0.0 (scaffolded
2026-09-08; extension layer and spec hardening 2026-09-13): language core,
canonical writer, plugin registry with declared protocol support, standard
packs (theme, avatars, data, markdown, web, charts, reveal, docs), docsparse's plugin, CLI,
demo export. Open (SPEC §13): cross-document templates, multiple template
inheritance, non-comma array separators. Deferred: the htmx 4 migration.
Departures from the spec (e.g. `validate()` raising on array foreign keys, chart
blocks raising, the inert layering test): ARCHITECTURE.md *Known gaps*.
