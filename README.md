# mdtyparse

Typed Markdown (TMD) **v1.0** parser — `.mdty` / `.mdtyped` structured data.

TMD keeps CSV's scannable tabular shape but adds a type system, explicit
nulls, rich types, metadata, multi-dataset documents, and relationships — all
in syntax that is valid, readable Markdown. On top of that core, **everything
else is a plugin**: concepts, syntaxes, blocks and converters are declared,
never hardcoded (see `SPEC.md` §10).

**Templates** make schema reuse real: declare a set of columns once — types,
constraints, annotations, foreign keys — and let datasets (or other templates)
extend it, merging redeclarations under a declared strategy
(`override` · `merge` · `keep` · `error`).

~~~mdty
```template(milestone, merge=merge)
year: int [2010..2024] "Year"
source: str? -> Sources.id
@ui.table(group=year, rollup=union)
```

> template: milestone

# Milestones

| year | source: str? | simd: bool @ui.check |
|------|--------------|----------------------|
~~~

Documents may also carry **comments** (`%%` to end of line, `<!-- … -->`
blocks — anywhere the parser looks at structure) and **embedded content**:
typed payloads of a declared syntax, inline in a cell or fenced, as raw text,
decoded bytes (`base64`/`hex`) or compressed bytes (`gzip`/`zlib`/`zstd`).

~~~mdty
| id: int | icon: embed(svg, encoding=base64) |
|---------|---------------------------------------|
| 1       | PHN2ZyB4bWxucz0i…                     |

```embed(mermaid, encoding=base64, compression=gzip)
H4sIAAAA…
```
~~~

See `examples/README.md` for the whole categorised set — `basics/`
(types, sentinels, templates, relationships), `presentation/` (themes,
glyphs, layouts, cards, panes), `charts/` (a KPI dashboard), `decks/`
(a reveal.js deck) and `structured/` (embeds plus the flagship
`structured/web/simd-crypto-timeline.mdty`). Every example validates clean,
and the test suite asserts it.

## Install

```bash
uv sync          # from this subproject root
```

## Protocol and versions

Typed Markdown is **protocol v1.0.0** — `SPEC.md` in this repository is the
canonical definition — while this package versions independently
(`mdty version` prints both, plus the resource counts and every plugin's
declared protocol range).

- **Documents** declare their version in the metadata blockquote
  (`> version: 1.0`, alias `1.0.0`); both are accepted, neither is written
  back as the other.  The file is UTF-8: a leading BOM is tolerated, LF and
  CRLF both work, and nothing else about the document is normalised.
- **The error model is explicit** (§14 of the spec): malformed structure — a
  row without its closing `|`, a duplicate column name, an unclosed comment,
  fence or frontmatter block, a repeated type modifier — is a **parse
  error**; a well-formed document is never rejected for the extensions it
  uses — a wrong enum, range or dangling key is an *error*, an unknown
  concept, block, theme or glyph is a *warning*, and validation never raises.
- **Plugins** declare the protocol range they implement — a minimum
  (`Support("1.0")` → `>=1.0`) or an exact pin (`Support("1.0",
  pinned="1.0.0")`), and the registry refuses one that does not cover this
  build.  Additive change is the norm: a v1.0.0 document that uses a concept,
  block, syntax, theme or glyph this build has never seen still parses —
  validation warns, renderers degrade.
- **Output is self-contained**: typed content, images and diagrams travel as
  embedded payloads, the stylesheet, theme tokens and the page icon are inline,
  and nothing else is referenced from disk.  The page loads the htmx runtime
  from a pinned, integrity-checked CDN by default (`--no-htmx` removes it and
  leaves a zero-script page); the reveal deck likewise pins reveal.js.
- Full history of the phases: [`CHANGELOG.md`](CHANGELOG.md). Internal
  structure, layering and invariants: [`ARCHITECTURE.md`](ARCHITECTURE.md).

## CLI

```bash
mdty convert  <file.mdty> --to {json,csv,mdty,md,html,reveal,pdf,docx,xlsx} [--out FILE]
                [--title T] [--theme ID] [--scheme auto|light|dark]
                [--layout ID] [--htmx|--no-htmx] [--standalone|--fragment] [--no-avatar-network]
mdty parse    <file.mdty>   # parse + print datasets, annotations and blocks
mdty validate <file.mdty> [--kind ID] [--json]   # parse + run all validation checks (exit 1 on errors);
                          # --kind checks a document kind's shape (§10.14); --json adds line/col
mdty lint     <file.mdty> [--strict] [--no-html] [--json] [--level draft|review|publish|ci]
                          [--groups safety,links,…] [--compat REPORT.json]
                          # validate + the source security rules + the rendered-html screen, printed as one
                          # checks report (SPEC §14.9); --level grades it, --groups narrows it, --compat diffs
                          # it against a stored report (exit 1 only on drift)
mdty expand   <file.mdty> [--resolve DIR] [--at ISO] [--actor NAME] [--out FILE] [--json]
                          # fetch every include and print the expanded document (§10.15)
mdty format   <file.mdty> [--check] [--out FILE]   # re-emit canonical text; --check fails if not canonical
mdty to-json  <file.mdty>   # emit JSON (sentinels as "MISSING"/"UNKNOWN"/"N/A")
mdty to-csv   <file.mdty>   # flatten to CSV (dot-path columns)
mdty info     <file.mdty>   # datasets, columns, types, row counts
mdty version                # implementation, protocol, document and resource versions

mdty concepts tree|search|show    # the indexed concept taxonomy
mdty syntaxes list|show           # id, MIME, kind, extensions, converter?
mdty blocks   list|show           # block property DSL + render targets
mdty kinds    list|show [file]    # declared document kinds; `schema ID` prints a skeleton document
mdty templates list <file.mdty>         # templates a document declares, extends, merge strategy
mdty templates show <file.mdty> <name>  # one template's effective columns, annotations, policy
mdty themes   list|show           # palettes and their colour tokens, scheme by scheme
mdty layouts  list|show           # page/section widths and arrangements
mdty icons    list [--search x]   # the vector glyphs providers declare
mdty emojis   list [--search x]   # emoji shortcodes and aliases
mdty avatars  list|resolve        # avatar providers, entity kinds, what a row resolves to
mdty plugins  list|info           # what is installed and what it contributes
```

Every file command takes exactly **one** file (no shell globs). `mdty --verbose
<command>` turns on DEBUG logging; `MDTY_LOG_LEVEL` sets the default level and
`MDTY_LOGS_DIR` the directory of the rotating `mdtyparse.log` (default
`~/.bdutils/mdtyparse/logs/`).

`--to` accepts a target id, a **file extension** (`.html`) or a **MIME type**
(`text/html`):

```bash
mdty convert report.mdty --to .html
mdty convert report.mdty --to text/markdown --out report.md
mdty convert report.mdty --to mdty --out canonical.mdty   # canonical rewrite
```

`--to md` is the **docsparse hand-off**: clean Markdown with the type
annotations stripped (each dataset becomes a plain pipe table), which
`docsparse convert to-pdf|to-docx` consumes.
`--to mdty` is the **round-trip**: the canonical writer re-emits source form
(see §9.1 of the spec) — parsing the output yields the same document model,
comments excepted (they are dropped):
`to_jsonable(parse(write_document(doc))) == to_jsonable(doc)`, and writing the
result again is byte-identical.
`--to reveal` is the **deck**: one slide per row of a `slides` block (`title`,
`body`, `notes`, `fragment`), themed by the same colour tokens as the page.
`--to md --keep-types` writes the **schema-bearing** Markdown (typed header
row and canonical cells), so `mdty → md → mdty` keeps the datasets; the plain
`--to md` is the renderer hand-off that drops the schema on purpose.
`--to pdf`, `--to docx` and `--to xlsx` come from **docsparse**: it publishes
the `mdty.docsparse` plugin through mdtyparse's entry-point group, so those
targets exist exactly when it is installed (write binaries with `--out`, and
nothing touches disk on the way).

### Presentation

Colour, glyphs and components are resources, not hardcoded style (§10.7):

```tmd
> theme: contrast
> scheme: auto

# Team

| name: str | icon: str @ui.glyph | on-call: bool @ui.check(glyph=circle-check) |
|-----------|------------------|----------------------------------|
| Ada       | rocket           | true                             |
| Grace     | star             | true                             |

```cards
title: name
icon: icon
columns: 2
```
```

The built-in `mdty.theme` pack ships the `default` and `contrast` palettes,
a 24x24 icon set, an emoji table and the **layouts** (`narrow` *(default)*,
`wide`, `full`, `grid`, `flex` — `> layout: wide` for the page,
`@ui.layout(mode=grid, columns=3)` for one section; `--layout` overrides);
plugins add more. `@ui.icon`, `@ui.emoji` and `@ui.glyph` render glyphs in
cells, `cards`/`panes` turn rows into layout, and the html target is
**htmx-native by default** (`--no-htmx` for a scriptless page, `--fragment`
for content only).

`@css.color` paints from the palette, in the two forms a document needs:

```tmd
# States

| state: enum(ok\|degraded\|down) @css.color(value=ok, token=positive) @css.color(value=down, token=danger) |
|---|
| ok |

# Palette

%% No `value=`: each cell names its own token, and renders as a swatch.

| token: str @css.color |
|---|
| accent |
| accent-text |
| danger |
```

With `value=` the **text** is coloured (states, severities — anything read as
a word); without it the cell **names its colour** and gets a swatch, which is
how the gallery shows all twelve tokens without asking anyone to read
text in a background colour.  Either way the value is a theme variable, so a
`> theme:` or `--scheme` switch repaints everything.

### Avatars

`@ui.avatar` puts an entity's image beside its label, resolved row by row through a provider chain — the row's own
image, Gravatar (from a *hash* column, never an email), the favicon CDN (`domain`), DiceBear art per entity kind, and
always, last, offline initials:

```tmd
| name: str @ui.avatar(kind=contact, src=photo, hash=gravatar) | photo: str? | gravatar: str? |
|---|---|---|
| Ada Quill | | 205e460b479e2e5b48aec07710c08d50 |
```

Remote avatars fall back without a script (nested `<object>`), and `untrusted` renders reference nothing remote.
`mdty avatars list` shows providers and kinds, `mdty avatars resolve "Ada Quill" --kind contact --hash …` what a row
resolves to. A host registers providers/kinds through the plugin API (`SimplePlugin(avatar_providers=…, avatar_kinds=…)`).

### Charts

Structured data draws itself: a chart is a block bound to columns (§10.11).

```tmd
| quarter: str | emea: float | amer: float |
|--------------|-------------|-------------|
| Q1 2025 | 2.4 | 3.1 |
| Q2 2025 | 2.9 | 3.4 |

```chart-bar
x: quarter
y: emea, amer
title: Revenue (€M)
```
```

`chart-bar`, `chart-line` and `chart-donut` ship in `mdty.charts`; series
colours are theme tokens, tooltips are native `<title>` elements, and a
plugin adds a new chart type by declaring a block and reusing the shared
scales/axis/legend primitives (`bdutils_mdtyparse.plugins.std.charts`).

### Nested values

A column may hold a structure — a dot-path pair (`address.city`, `address.zip`),
an inline object (`host: {region: {code: str, zone: int}}`) or objects inside an
array (`geo: {lat: float, lon: float}[]`) — and every target renders it as
*data* rather than a JSON blob:

```tmd
| name: str | address.city: str | host: {region: {code: str, zone: int}} |
|-----------|------------------|--------------------------------------------|
| edge-01   | Berlin           | {region: {code: eu-central, zone: 1}}       |
```

```bash
mdty convert nested.mdty --to html   # city: Berlin   region: code: eu-central, zone: 1
mdty convert nested.mdty --to csv    # address.city, host.region.code, host.region.zone
mdty convert nested.mdty --to json   # {"host": {"region": {"code": …}}}
```

`html` and `md` render `key: value` pairs, `csv` flattens to dotted columns
(a spreadsheet has no nesting) and `json` keeps the structure it always had.
See [`examples/structured/nested.mdty`](examples/structured/nested.mdty).

## Library

```python
from bdutils_mdtyparse import MISSING, UNKNOWN, NA, parse, parse_file, to_jsonable, validate
from bdutils_mdtyparse.language import write_document
from bdutils_mdtyparse.plugins import convert
from bdutils_mdtyparse.protocol import PROTOCOL_VERSION, Support
from bdutils_mdtyparse.vocabulary.resources import Resources, Theme

doc = parse(text)  # Document(datasets=[...], templates={...}); parse_file(path) reads UTF-8 from disk
issues = validate(doc)  # list[Issue] — errors and warnings
html = convert(doc, "html")  # registry-driven: plugins provide the target
source = write_document(doc)  # canonical .mdty: to_jsonable(parse(source)) == to_jsonable(doc)
```

`parse` raises `MdtyParseError` (structure) or `MdtyTypeError` (a literal or type
expression that does not parse); `parse_file` also raises `MdtyFileError`;
`convert` raises `MdtyConversionError`; `validate` returns findings instead of
raising. All derive from `MdtyError`. `lint(doc)` adds the source security
rules (`SecurityCode`), and `bdutils_mdtyparse.report` is the one place the
findings become the platform's `CheckReport` (`report_of(issues, level=…)`) —
the same shape `mdty lint --json` prints and every other checks surface uses.

Positions: a `MdtyParseError`/`MdtyTypeError` has `.line` (1-based) and `.column`
(1-based offset on that line, when the error is about one cell or header cell),
and an `Issue` has `.line`/`.col` (`None` for a document built in memory). They
never change a message, an exit code or `to_jsonable()`; `mdty validate --json`
prints them (`{"ok": …, "error": {kind, message, line, column} | null, "issues": […]}`).

Plugins register concepts (annotation vocabulary), syntaxes (id/MIME/extension
/ DSL), blocks (components with a property DSL and per-target renderers),
document kinds (a declared shape validation checks a document against, §10.14)
and converters — built-ins and third-party alike, the latter through the
entry-point group `bdutils_mdtyparse.plugins`. Every plugin declares the
protocol range it works with — `PluginInfo(..., support=Support("1.0"))` for
`>=1.0`, optionally pinned (`Support("1.0", pinned="1.0.0")` → `==1.0.0`) —
and the registry refuses one that does not cover this build's
`PROTOCOL_VERSION`; out-of-range entry points are skipped with a logged reason.

Sentinels are module-level singletons, compared with `is`, never conflated
with `None`:

| Cell | Value |
|---|---|
| `null` | `None` |
| *(empty)* | `MISSING` |
| `UNKNOWN` | `UNKNOWN` |
| `N/A` | `NA` |
| `nan` | `float("nan")` (float columns) |

## Deterministic file start

A `.mdty` file's metadata blockquote always starts with enum-constrained
typed values so a parser can identify the format without guessing:

```mdty
> format: mdty
> version: 1.0
> description: Contacts exported for the Q3 campaign
> count: 2
> required: true

# Contacts

| id: int | name: str | email: str? | active: bool |
|---------|-----------|-------------|--------------|
| 1       | Alice     | a@b.com     | true         |
```

`format` ∈ {`mdty`, `mdtyped`, `tmd`} (tmd = deprecated alias), `version` ∈
{`1.0`, `1.0.0`}. `required: true|false` says whether the dataset must be
present (e.g. for prompt completeness). Unknown metadata keys are allowed
(forward-compatible).

## Development

```bash
uv sync                            # from this subproject root
uv run pytest -q                   # default lane: hermetic, incl. the example contract
uv run pytest -m slow              # opt-in: the one real docsparse render
uv run ruff check src && uv run ruff format --check src
uv run ty check
find examples -name '*.mdty' -not -path '*/_demo/*' -exec uv run mdty validate {} \;   # one file per call
python .setup/scripts/rebuild.py   # regenerate examples/_demo/ (see below)
```

The default lane never touches a database, Docker or the network, and nothing in
this package imports docsparse: its document targets arrive as an entry-point
plugin, and `mdty lint`'s rendered-HTML screen is reached lazily (the CLI
reports the skip). Run the suite in the project's own venv (`uv run pytest`).

### The demo export

`.setup/scripts/rebuild.py` writes **every example in every target** into
`examples/_demo/` — html, md, mdty, reveal, json and csv by default, plus
pdf/docx/xlsx with `--documents` when docsparse is installed:

```bash
python .setup/scripts/rebuild.py                     # all examples, static targets
python .setup/scripts/rebuild.py --to html --clean   # just the pages, from scratch
python .setup/scripts/rebuild.py --only 'charts/*'   # one category
```

The tree is generated and git-ignored (`examples/_demo/`). Its html side is a
**browsable mirror** — each page sits next to its `.mdty` source and
`README.md` is copied in, so the catalog's relative links resolve — and every
target directory gets an **index in its own type** when that type can link
(`html/index.html` is a page of cards, `md/index.md` a linked list), falling
back to a plain-Markdown `index.md` where it cannot (`json/`, `csv/`, the
decks, docsparse's output).  Each run also writes `manifest.json` and a
`README.md` index of the run. Two guarantees make it useful as a check rather
than a souvenir: re-running is idempotent, and every `--to mdty` rewrite in it
re-validates clean.

### Browsing the demo

A server is needed to browse it: the pages link to each other relatively and
the panes let htmx fetch fragments, and `file://` treats every file as its own
origin. One command builds the export if it is missing and serves the whole
tree:

```bash
.setup/serve-demo.sh                 # → http://127.0.0.1:8798/html/index.html
.setup/serve-demo.sh --rebuild --open
```

`.setup/serve-demo.sh` is plain bash + the stdlib — no dependencies — and the
same story is written down in [`.setup/README.md`](.setup/README.md).

### Output contract

The html target pins **Baseline 2024** (Chrome/Edge 111+, Safari 16.4+,
Firefox 121+): CSS nesting, `:has()`, custom properties, `color-scheme`,
`<details name=…>`, `prefers-color-scheme` — no polyfill, no prefixes, no
feature detection. Styles, tokens and the page icon are inline, one runtime is
loaded from a pinned, integrity-checked CDN, and `--fragment` (host-provided
tokens) is the only output that is not self-contained by construction.
