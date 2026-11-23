# Changelog

Protocol **1.0.0** is fixed by `SPEC.md`; this changelog records the phases of
the reference implementation (`bdutils_mdtyparse`, CLI `mdty`).  Every phase
below is additive for the protocol: a v1.0.0 document written by an earlier
phase still parses, and validation warns — never fails — on content that only
a later phase understands.

## [Unreleased]

### Removed (2026-11-23)
- `tools.demo.exports_for` (a two-field wrapper of `target()`; callers read `target(name).directory` / `.suffix`).

### Security
- `@ui.avatar`: a row's own remote `src` photo renders as a CSS background layer, never an `<object>` (an object runs
  the script of an attacker-hosted SVG); the URL is percent-encoded so it cannot leave its `style` attribute.

### Added
- `@ui.hidden` (pack `mdty.avatars`): a column kept as data but not shown in the html grid — for the image/hash
  columns an avatar reads.
- **Avatars** (`@ui.avatar`, pack `mdty.avatars`): an entity's image beside its label, resolved per row through a provider
  chain (`src → gravatar → logodev → favicon → dicebear → initials`). New resources `AvatarProvider` / `AvatarKind`
  (plugin-provided, registry-indexed; `SimplePlugin(avatar_providers=…, avatar_kinds=…)`), `Resources.avatars`,
  `ConvertOptions.avatar_network`, the 42 entity kinds of the portal's DiceBear map, `mdty avatars list|resolve`, the
  `examples/presentation/avatars.mdty` example. Remote avatars degrade through nested `<object>` fallbacks to offline
  initials; untrusted / `avatar_network=False` renders are self-contained.

### Fixed
- **A kind's header may carry an escaped pipe** (``enum(x86\|arm)``, §4.2): ``SectionSpec.rejection`` split the
  declared header row on every ``|`` and cut a union type in half, rejecting a legitimate declaration — the
  backoffice's ``bundle-unit`` kind (an ``enum(base|module|template|policy)`` column) could not register. The row
  is now split by the format's own rule (``language.lexer.split_row``), one spelling of "split a row" for
  documents and declarations alike.

### Added
- **A host can resolve the theme a document references (§10.7).** `> theme: <scheme>:<name>[@<version>]`
  (`design:acme-solar@1.2.0`) now resolves through `ConvertOptions.theme_resolver` — a callable
  `ThemeRef -> Theme | None` the host supplies — so a palette the plugin registry does not provide (an
  organisation's approved brand theme) renders exactly like a provided id. `parse_theme_ref` tells a reference
  from a plain id; an unresolved reference keeps the documented behaviour (default theme + validation warning).
- **The preview contract (§10.16): `preview.nodes` / `preview.node_html` / `preview.text`.** An editor diffs a
  document instead of re-rendering it: every addressable node (each section, and each prose run inside it) with its
  address (the value `data-mdty-node` carries), its content hash, its type and its source span; one node's HTML
  rendered on its own, byte-identical to that element of a full render; and the document as plain text. A
  section's hash covers what the section itself owns (name, lead-in, table, blocks) and *not* its prose runs, so
  editing one paragraph patches that paragraph. The rendered page now marks every `<section>` with
  `data-mdty-node`/`data-mdty-lines`, and a heading's `data-mdty-node` is its anchor id (a paragraph keeps its
  content hash). `plugins/std/html_render.py` exposes `render_section`/`cell_text` and `language/writer.py`
  exposes `write_dataset` — the same functions their own targets use, never a second copy.

### Changed
- **The `md` hand-off is a document again: it carries each section's heading and its prose (SPEC §9.2).** The
  presentation form (`mdty convert --to md`, the spellings docsparse's PDF/DOCX converters and the exports API
  consume) dropped every section title and every prose paragraph the 1.1 document layer preserves — a rendered
  PDF of a document with paragraphs showed only its tables. It now writes `# <name>`, the description lines as a
  list, and the section's prose verbatim in document order around the table (`Dataset.content()`), plus its embeds;
  blocks and includes still have no Markdown spelling and are not carried. `--keep-types` (the schema form) is
  unchanged.
- **The prose index renders through the one Markdown engine (MD-P2's last remainder)**: `plugins/std/prose_html.py`
  no longer renders Markdown itself — each `ProseNode` goes to `bdutils_mdtyparse.prose.to_html`, so a heading,
  paragraph, list (nested, tight or loose), quote, fence, table or rule looks exactly as it does in a rendered
  document, and docsparse's PDF/HTML paths and mdty's page cannot drift. The module kept what is the *document
  layer's* rather than Markdown's: the node contract (`data-mdty-node`, `data-mdty-lines`, a heading's anchor `id`,
  its `{#anchor}` suffix) and the figure placeholder (a standalone image is a labelled `figure.figure-placeholder`,
  never an inline fetch). `prose.ProseFragment` now carries its `elements` beside the serialized `html` (one
  rendering, two views) and `prose.dom.Tag` gained `figure`/`figcaption` plus `Attr.ID`, so a caller adds attributes
  with the same serializer instead of editing text. Link policy is the engine's profile (`http`/`https`/`mailto`/
  `tel`; notably `tel:` now renders, it did not before), and prose images degrade to alt text by default.
- **docsparse's document targets are now its own plugin, and the `bridges/` package is gone (MD-P2's plugin half,
  §10.12)**: docsparse publishes `mdty.docsparse` (pdf/docx/xlsx) through the entry-point group
  `bdutils_mdtyparse.plugins` and renders from the Markdown *text* in memory, so the temp-directory round trip and
  the `mdtyparse → docsparse` import both disappear. This package keeps `lint_html`'s screen as the single guarded
  use of docsparse (an `importlib.util.find_spec` check, reported as a skip when absent); `standard_plugins()` is
  now exactly this build's own set. No document, target id or CLI surface changed.

### Fixed
- **The known-gaps list is down to two (2026-10-07)**: the `md` target hands a rich-text `str` cell on unchanged
  (§3.5 — it was flattening it through `to_plain`, which the code's own comment contradicted), `mdty concepts
  tree|search|show` read the registry's composed taxonomy instead of the built-in packs alone (so `ui.chart*` and
  third-party concepts appear), an unknown `--status` is a usage error (exit 2) instead of an escaped `ValueError`,
  and an unsatisfiable settings value (`MDTY_LOGS_DIR` outside the managed roots) prints one red
  `Configuration error:` line and exits 2 instead of a pydantic traceback. The other seven entries of
  ARCHITECTURE's *Known gaps* were verified fixed and removed (the list now names only `to_jsonable`'s
  incompleteness, settled in MD-P9, and the `md` target's default headings, which is deliberate).

### Added
- **Includes are fetched by one explicit call (MD-P3, §10.15)**: `bdutils_mdtyparse.includes.expand(document,
  resolver, *, limits, at, actor)` asks the host's `Resolver` for each `include(...)` fence, splices the resolved
  document's sections in place of the fence (a renamed or `as`-prefixed section lands beside the one that carried
  it), moves its preamble prose there, merges its templates (prefixed by `as`), drops its identity metadata,
  tags every spliced section with the reference it came from — so a later finding names the *include* as its
  `source` — and appends one `imported` row per include to `mdty.provenance`. A cycle, a depth past
  `ParseLimits.include_depth`, more includes than `ParseLimits.includes`, an included set past `expanded_bytes`, a
  section name the host already has, a template clash and an `only=` naming nothing are all `MdtyIncludeError`,
  so an expansion happens completely or not at all; the stored document keeps its include. `mdty expand`
  (`--resolve`, `--at`, `--actor`, `--out`, `--json`) and `mdty format` (`--check`) are the CLI surfaces, and
  `FileResolver` is the `file:` resolver the CLI and tests use (it refuses any path outside its root).
- **Document kinds (MD-P3, §10.14)**: a kind is a *declaration*, not code — the metadata keys a document must
  carry, the sections it must (or may) have, what each holds (a typed dataset, prose, an embed, a block, anything),
  the exact header row, the row bounds, the block types a section allows and whether extra columns or extra
  sections are acceptable. A document says which kind it is (`> kind: meeting-record`, `> kind_version: 2`) and one
  generic pass checks it: `bdutils_mdtyparse.kinds.check_kind`, reached through `validate(document, kind=…)` (the
  document's own `kind:` when the caller names none, a warning when nobody registered it). Findings are
  `mdty.kind.*` — `missing_section`, `bad_shape`, `column_mismatch`, `row_range`, `unknown_block` and a required
  `unknown_meta` are errors (a claim that is false), while `unknown`, `unknown_section` and a `version_ahead` warn
  (a document from a newer producer must still load). Kinds are registered like everything else
  (`SimplePlugin(kinds=…)`, the entry-point group) and this build ships exactly one, `generic`. Reading through a
  kind is `Dataset.records(Model)` / `Document.bind({"Meeting": Meeting, …})` — one model per row, columns as
  keyword arguments, sentinels as `None`, any callable constructor (no validation library imported); an older
  `kind_version` may register an `upgrade(document, from_version)` the *reader* calls, never validation. Surface:
  `mdty kinds list|show|schema` and `mdty validate --kind`. The shared manifest declares the labels
  (`check_set_version` 9).
- **`mdty convert --to md --keep-types` (MD-P2's remaining half, §6.1/§6.3)**: the `md` target's renderer hand-off
  strips the schema on purpose (labels, `&#10003;` glyphs, flattened rich text — cells that need not re-parse); the
  new flag writes the *schema-bearing* form instead — metadata block, `# <dataset>` headings and the canonical typed
  header row and cells — so `mdty → md → mdty` restores the same datasets (names, descriptions, columns with types,
  ranges, enums, labels and annotations, and rows). The declarations come from the canonical writer
  (`language.writer.write_metadata`/`write_column`/`write_cell`, now public), never a second spelling; blocks,
  templates, includes and comments are still not carried. Documented in SPEC §9.2; the round trip is an assertion in
  `tests/test_plugins.py` and the flag is driven through the CLI in `tests/test_cli.py`.
- **The data-shape half of LC-P5 (`check_set_version` 8)**: a presentation binding is now judged against the data it
  names, not just against spelling.
  - `mdty.binding.column_type` — the column a binding names must serve its view: a chart series is `int`/`float`, a
    slide's `fragment` and every explicit timeline lane are `bool`, a card's `media` is an `embed(<syntax>)`, a glyph
    column is text, and `@ui.check` itself marks a bool column. Judged for both carriers — an annotation argument
    (`@ui.cards(media=…)`) and a block property (`cards`, `timeline`). `Param`/`Concept` gain a `ColumnRole`
    (`vocabulary/concepts.py`) declared in the catalog, so the expectation is data, not a rule list.
  - `mdty.annotation.value_unused` — a `value=` (`@ui.label`, `@ui.marker`, `@css.color`) that occurs in no row of its
    column and is not declared by its `enum(...)` labels nothing; compared against the document's own literals via the
    new public `write_cell`.
  - `mdty.glyph.unknown` now also covers columns *bound* by a GLYPH-role property (`cards icon=…`), reported once per
    column/cell however many ways the column is a glyph source.
  - `lanes` is a column reference (it was `str`): its names are checked for existence, and comma-separated column
    arguments are split in annotations too (the block rule, §10.3). SPEC §10.1/§10.3/§10.8/§14.4 document all of it;
    a fixture that annotated an `enum` column `@ui.check` was corrected.

### Added
- **`mdty lint` is a checks report** (checks plan §46/§47, LC-P2 + LC-P8): every code this package can emit is now a
  declared label in the shared checks manifest (`checkszero` — area `mdty`, group + per-level severity), and the command
  grades and narrows it like every other surface in the platform:
  - `--level draft|review|publish|ci` (default `review`) — the same document reports `info` for a draft and `error` at
    a publish gate; `--groups a,b` keeps only those policy groups (an unknown name is a usage error, never a silent pass).
  - `--json` prints the shared report shape (`kind`/`level`/`check_set_version`/`engine_version`/`findings[{label,
    message, where, group, severity, fix, params}]`) with a `checked` sibling saying which passes ran; a file that does
    not parse is the same shape, one finding labelled by the failure's own code. The old `{ok, protocol, version, error,
    issues, rendered_html}` object is gone — no aliases.
  - `--compat REPORT.json` compares the run against a stored report: exit 1 on `drift`, 0 on `match`/`recheck`, 2 on an
    unreadable file.
  - Exit code = the document's own verdict **or** the running level's errors, or any finding under `--strict`: a level
    can raise the bar, never lower the document's.
- **`report.py`** — the one place `Issue`s become a `CheckReport` (`finding_of`, `report_of`, `own_error`,
  `ENGINE_VERSION` = `mdty.<PROTOCOL_VERSION>`); `codes.py` gains a `SecurityCode` enum (the seven `mdty.security.*`
  source-rule labels) and `Code.RENDER_FAILED`.
- **SPEC §14.9** documents the code families, the levels/groups/manifest binding and the CLI surface;
  `tests/test_codes.py` enumerates every emitted code against the manifest and the spec section.

### Added
- **The semantic pack's first tranche (checks plan §46 LC-P5)**: five `validate` findings about what a reader is
  told and about the outline — `mdty.link.text_missing` (a link with no text), `mdty.link.text_weak` (link text
  that is the target itself or a generic phrase like `here`), `mdty.figure.alt_missing` (an image with no alt),
  `mdty.figure.alt_filename` (alt text that names the file) and `mdty.heading.order` (a heading level that skips a
  step, or a document that starts below `#` — unless its `title` lives in metadata). All five are group
  `accessibility` in the shared manifest at `check_set_version` 6: advisory at every level a person drives, an
  error only in CI, because none of them makes a document's claims false. `Link` gains an ``autolink`` flag so a
  bare `<https://…>` is never judged as weak link text, and SPEC §14.4/§14.9 document the families.

### Changed
- **Lint codes take their declared spellings** (checks plan §46): `security.*` → `mdty.security.*` (`script`,
  `raw_html`, `js_url`, `data_url`, `event_handler`, `inline_embed`, `regex_backtracking`) and `render.failed` →
  `mdty.render.failed`. No aliases: a consumer matching the old spellings must move with them.
- **The post-render HTML screen's codes follow docsparse's §3 re-spell** (checks plan §46, LC-P2): the security set
  `lint.py` filters on is now `html.script.present`, `html.iframe.present`, `html.attr.event_handler`, `html.url.scheme`,
  `html.src.remote` (and `html.element.removed` stays the email lane's) — one spelling platform-wide, the strings checked
  against docsparse's `IssueCode`/manifest by that repo's registration test. No aliases: a consumer matching the old
  spellings must move with them.

## 2026-10-05 — The prose engine (Markdown → HTML) moves in (plan §43 MD-P2)

No protocol change. The platform's one CommonMark-subset renderer, moved from
docsparse's `htmlkit` (that copy is deleted; docsparse now depends on this
package and renders through it, and its `HTMLKIT_VERSION` goldens pin the move
byte for byte).

- **`prose/`** — `to_html` (fragment), `wrap_document` (page), `ProseFragment`,
  `ProseOptions` (`heading_offset`, `soft_breaks`, `autolink`, `images`,
  `allow_relative_links`), `ImageMode`, `SoftBreak`; `prose/dom.py` is the
  `Element`/`Tag`/`Attr` tree and the one serializer (docsparse's CSS passes
  reuse it), `prose/text.py` the input cleaning and URL-scheme helpers.
- **Policy is injected**: `prose/profile.py` — `ProseProfile` (links, images,
  lists, code fence class, document wrapper) with `default_profile()` holding
  the platform's copy defaults (docsparse's `markdown_policy.toml`, deleted with
  the move).
- **Bounds are `ParseLimits`**: the engine is the first enforcer of
  `prose_nodes` and `list_depth`, and `ParseLimits` gains three fields the
  engine already enforced — `block_chars` (prose block source), `table_cells`
  (one table) and `ops` (work budget per pass, `mdty.limit.ops`), each with a
  trusted and an untrusted value.
- **Findings**: four `Code`s — `mdty.prose.raw_html`, `mdty.prose.link_scheme`,
  `mdty.prose.image_refused`, `mdty.prose.control_chars` — replacing docsparse's
  `markdown.*` spellings (breaking, no aliases).
- **Tests**: the engine's 99 unit tests move with it (`tests/test_prose_engine.py`).

## 2026-10-05 — Bounded embed decode + codes on the CLI JSON errors

No protocol change; additive. The `ParseLimits` contract's first enforcement
site (the mdty plan §11 hardening, `untrusted` profile).

- **Bounded embed decode**: `Embed.to_bytes`/`to_text`/`size` take
  `limits=` (a `ParseLimits`). `embed_bytes` is enforced **while
  decompressing** — zlib/gzip through `decompressobj(…, max_length)`, zstd
  through `ZstdDecompressor.decompress(data, max_length)` — so a
  decompression bomb is refused at the bound and never materialised
  (`LimitError.actual` stays `None`); `embed_ratio` (decoded : encoded) is
  checked after. `None` (the default) keeps the unbounded trusted read.
- **CLI JSON error envelopes** (`validate --json`) carry
  `error.code` — the exception's stable code (`mdty.type.syntax`,
  `mdty.limit.<name>`, …); `null` for `MdtyFileError`, which has none. (`lint
  --json` no longer prints an envelope: a parse failure is a finding in its
  report — see the checks entry above.)
- **Public surface**: `Limit`, `ParseLimits`, `TRUSTED_LIMITS`,
  `UNTRUSTED_LIMITS` and `LimitError` are exported from the package façade.
- `tests/test_limits.py` pins the contract: every `Limit` names a field, the
  untrusted preset is never looser, `check()` raises a located
  `mdty.limit.<name>` error (passing at the bound), each error class carries
  its default code without touching `str(exc)`, and the bomb guard fires for
  gzip/zlib/zstd while a truncated stream stays a type error.

## 2026-10-05 — `mdty lint`: strict source checks + generated-html screening

No protocol change; additive. The mdty core-primitive plan's §11 hardening
starts here, at the check layer (the parser-side untrusted flag is still
open).

- **`lint.py`**: `lint(document)` = `validate()` plus source security rules
  (script/raw-HTML shapes, `[text](javascript:…)` targets, `data:text/html`
  targets, inline `on…=` handlers, `embed(html|svg)` inlining, and a
  backtracking-looking-regex heuristic); `lint_html(html)` delegates the
  *generated* HTML screening to **docsparse's canonical
  `htmlkit.screen_html`** — one policy and one implementation shared with
  its neutralising pass, codes `html.script` / `html.iframe` /
  `html.event_handler` / `html.url_scheme` / `html.remote_src` with
  positions — instead of a second set of regexes. docsparse is an optional
  collaboration (same rule as the pdf/docx bridges): `html_screen_available()`
  reports it, and the CLI says when the post-render screen was skipped
  rather than calling the document clean. Severities: `error` = do not
  render untrusted; `warning` = review (inline embeds and remote fetches
  are features for trusted documents).
- **`Issue.code`**: stable machine-readable rule ids (`compare`-included,
  appended after the position fields so positional construction is
  unchanged; serialised as `"code"`, `null` for validate's own findings).
- **CLI `mdty lint <file>`**: runs the source rules, renders a chrome-free
  html fragment (`standalone=False, htmx=False`) and lints that output too
  (pre- and post-render validation); `--strict` fails on warnings, `--json`
  prints `{ok, protocol, version, issues, rendered_html}`, `--no-html` skips
  the render; a render failure is a `render.failed` finding, not a crash.
  Exit 1 on errors (or any finding with `--strict`).

## 2026-10-04 — Source positions on parse errors and validation issues

No protocol change; additive (email-theming plan P1).

- **Parse errors**: `MdtyParseError`/`MdtyTypeError` gain optional keyword-only
  `line` and `column` (1-based; `.locate()` fills them once, innermost wins).
  `parse()` attaches the line being read to any error, and the exact position
  of a bad cell, header cell, metadata/frontmatter line, block property or
  template definition. `str(exc)` is unchanged.
- **Issues**: `Issue.line` / `Issue.col` (`compare=False`; `None` for in-memory
  documents) on every finding the validator makes; backed by `Dataset.line`,
  `Dataset.row_positions`, `Column.line/col`, `Metadata.line/key_lines`,
  `Block.property_lines`, `MergeNote.line`. Lexer: `split_row_spans`,
  `position_in`, `strip_body_comments_numbered`.
- **CLI**: `mdty validate --json` (one JSON object with positions; same exit
  codes). The text report, `to-json` and every converter output are
  byte-identical (checked against the previous release over every example).

## 2026-10-03 — Docs reconciled with the code; hermetic bridge tests

No protocol change.

- **Dependency**: `bdutils-identityzero` joined the dependency list (landed
  2026-10-02) — html anchor ids (`html_render._slug`) delegate to
  `bdutils_identityzero.normalize.slug_key` instead of an inline regex.
- **Tests**: the docsparse bridge tests fake the one seam to docsparse
  (`bridges.docsparse._run`), so the default lane never renders a
  PDF/DOCX/XLSX; the one real render stays as an opt-in `pytest -m slow` test
  (skipped without docsparse). The default lane touches no database, Docker or
  network (landed 2026-10-02).
- **Docs**: `agents.md` compacted to the repo template with the detail moved
  into `ARCHITECTURE.md`, which was corrected (dependencies, consumers, module
  map, what the layering test really enforces) and gained the contracts,
  invariants, output pins, a hardened-rule → code → test map and a *Known gaps*
  list; `README.md` library imports and `templates` CLI arguments fixed;
  `SPEC.md` §9.1/§10.2/§10.4/§10.7 reference details corrected (writer module
  path, syntax kinds, registry uniqueness rules, glyph versus theme resolution).

## Spec hardening — normative text, and the reference made to match

The spec grew from a description into a contract: §1.1 (requirement keywords,
roles, grammar notation), §1.2 (character model: UTF-8, BOM, line breaks,
exact matching), §3.4 (literal grammars — accepted vs canonical vs rejected,
per scalar), §3.5 (the rich-text subset, as a *rendering* contract), §4.6
(lexical rules: row framing, escaping, backtick cells, arrays, inline
objects), §5.2 (metadata blockquote and key rules, with the severity of every
key), a normative §8 grammar with eight well-formedness rules, §9.2
(round-trip and determinism guarantees), §9.3 (frontmatter, precisely — *no
YAML is interpreted*), §14 (role-based conformance and the **error model**),
§15 (security considerations) and §16 (references).

The implementation was brought into line.  This is the first phase that
rejects input an earlier build accepted — all of it in the direction of
refusing to guess:

- A **leading BOM** is tolerated (it used to break the first line, hiding
  frontmatter and misreading a first-line header as prose).
- A **table row that is not closed with `|`** is a parse error; the last cell
  of `| a | b` used to be dropped silently.
- A **separator row** counts only directly after the header row; elsewhere it
  is data, so a `|---|` value survives.  (A document without any separator
  still parses — a model often omits it, and the writer always emits it.)
- **Duplicate column names, repeated type modifiers and repeated inline-object
  fields** are parse errors (they used to be last-wins).
- **Metadata**: a `> prose` line is ignored instead of becoming a junk key; a
  malformed `count`/`required` is kept and reported instead of dropped;
  frontmatter and a blockquote merge instead of the blockquote replacing the
  frontmatter.
- **Unclosed `<!--` comments** are errors (document level and block bodies) —
  they used to swallow the rest of the file.
- The **writer writes `json` cells as JSON**: an object, array or string in a
  `json` column used to be written in TMD inline-object/array form and could
  not be read back at all (no round trip).  Array splitting is now
  bracket-aware too, so `json[]` cells holding nested arrays round-trip.
- New validation warnings: duplicate dataset names, and metadata values kept
  as written.

477 tests (18 new, one rewritten — it had pinned the comment-swallowing
behaviour), ruff + ty clean.

## Package structure — layers, and a minimal core

- **Layered, with the boundary meant to be enforced by a test**
  (`tests/test_architecture.py` reads the imports; as of 2026-10-03 only its
  root-module and core-size checks have teeth — see ARCHITECTURE.md
  *Layering*): `language/` (the format) ←
  `vocabulary/` (the declared vocabulary: concepts + catalog, resources) ←
  `plugins/` (the extension SPI) ← `plugins/std/` + `bridges/`; `cli/` and
  `tools/` are leaves, and the root modules are the façade and the platform.
- **`concepts/` is gone** — it was a package named after a domain word rather
  than a boundary.  The vocabulary is now `vocabulary/concepts.py` (the model),
  `vocabulary/taxonomy.py` (the index), `vocabulary/catalog.py` (the data) and
  `vocabulary/resources.py` (what providers declare).
- **The core pack is the protocol minimum**: `plugins/core.py` holds the
  `mdty` syntax, the canonical writer and the `core.*` concepts, and nothing
  else — the `json`/`csv` converters moved to the new `mdty.data` pack, and
  the reference implementation's other packs (theme, markdown, web, charts,
  reveal, documents) now live in `plugins/std/`, registered through the same
  API a third party uses.  A test pins core's size and contribution set so it
  cannot quietly grow again.
- `builtins/` as a parallel hierarchy is gone; `demo.py` moved to `tools/`.

## Nested data

- **Nested values parse everywhere they are declared**: an inline object may
  nest (`{region: {code: str, zone: int}}`) and an array may hold objects
  (`{lat: float, lon: float}[]`) — element splitting is brace-aware, so a
  `json[]` cell keeps the commas inside its literal too.
- **Rendering treats a structure as data, not a string**: `html` renders
  inline `key: value` pairs (keys quiet, values by the normal cell rules, to
  any depth), `md` renders the same in plain text with braced array elements,
  `csv` **flattens** an object into dotted columns (`host.region.code`, the
  author's field order first) while `json` keeps the structure and `mdty`
  re-emits source form.  No target dumps raw JSON into a cell a reader sees.
- New example [`examples/structured/nested.mdty`](examples/structured/nested.mdty)
  (inline objects, dot-path columns, objects in arrays, and a table of what
  each target does with them), linked from the gallery and the index; the
  contract tests in `tests/test_nested.py` pin all four renderings.

## Colour, baseline, tooling

- **Colour works in the page, not just the legend**: `@css.color(value=…,
  token=…)` now colours the cell **text**, and a bare `@css.color` says the
  cells name their own token — rendered as a **swatch** beside readable text,
  which is how the gallery's token table shows all twelve palette entries.  A
  cell naming something that is not a token renders plain and validation
  warns.
- **No undefined variables**: `:root` defines `--mdty-cols` (the structural
  default), every colour token is used by the stylesheet (`::selection`,
  warning/error notes, hints), and a test audits every rendered page for
  `var(--mdty-…)` references with no definition.
- **CSS baseline pinned**: the html target declares *Baseline 2024*
  (`CSS_BASELINE`), states it in SPEC §10.13 and marks it in the output, and
  adds `<meta name="color-scheme">` for the active scheme.
- **Demo export**: `bdutils_mdtyparse.demo` + `.setup/scripts/rebuild.py` (clizero)
  generate `examples/_demo/` — every example × html, md, mdty, reveal, json
  and csv (pdf/docx/xlsx behind `--bridge`) — with a browsable html mirror
  (page beside source, README copied in), **an index per target in that
  target's own type** (linked cards for html, links for md) or the
  plain-Markdown baseline where the format cannot link, plus a `manifest.json`
  and a run index.
- **Writer fixes the export surfaced**: extended templates no longer re-emit
  inherited columns as declarations (bare names instead, so the canonical form
  no longer warns under `merge=keep`), and a fenced-only section no longer
  grows an empty header row.  A new test asserts every example's `--to mdty`
  rewrite validates clean and is a fixed point.
- **Small API**: the exception family is exported from the package root
  (`from bdutils_mdtyparse import MdtyError`).
- **Reproducibility helper**: `.setup/serve-demo.sh` builds the demo export if
  it is missing and serves `examples/_demo/` on `127.0.0.1` (bash + stdlib
  only; `--port`, `--rebuild`, `--open`) — relative links and htmx fragment
  fetches need a real origin, so browsing the mirror needs a server.
  `.setup/README.md` documents it next to the existing version bumper.

## Docs and output hardening

- **Docs migrated to the implementation**: `SPEC.md` §13 now records what is
  still open versus answered since v1.0.0, the metadata example and the grammar
  cover `theme`/`scheme`/`layout`, `README.md` gained the protocol/version
  section and the full CLI surface, and `agents.md` gained a docs map plus the
  verification commands.
- **Examples are a linked catalog**: the gallery is the hub — a card per
  example beside the complete icon (39) and emoji (116) sheets, the token
  table and a live demo of all five layouts; `presentation/high-contrast.mdty`
  shows a palette switch with a forced scheme, `basics/first-table.mdty` now
  defines every metadata key and `basics/relationships.mdty` all four merge
  strategies, `basics/inventory.mdty` gained the cell shapes (rich text,
  multi-line, dot-path, quoting) and `structured/embeds.mdty` the
  hex/zlib/zstd payloads plus image, code, html and binary fences.  Tests keep
  the graph honest (a card per example, a README row per example).
- **Output assets pinned and integrity-checked**: htmx moved to 2.0.10 on
  jsdelivr with `integrity`/`crossorigin` (2.x is deliberate — htmx 4.0 is
  published but kept off npm `latest` until 2027), reveal.js 5.1.0 carries
  hashes for both the runtime and the stylesheet, and standalone pages inline
  their icon as a data URI — a page now fetches its runtime and nothing else.

## Presentation and structured data

- **Presentation layer** (`mdty.web`, `mdty.theme`, `mdty.reveal`): themes with
  colour tokens (`light`/`dark`/`auto`), 39 icons and 105 emoji as declared
  resources, page layouts (`narrow`, `wide`, `full`, `grid`, `flex`), cards and
  panes blocks, htmx-native standalone/fragment html, and reveal.js decks.
- **Structured data** (`mdty.charts`): `chart-bar`, `chart-line` and
  `chart-donut` blocks over the usual typed table — shared SVG geometry
  primitives, series colours from the theme, no client-side chart library.
- **Bridges** (`mdty.docsparse`): `--to pdf|docx|xlsx` converts through the
  docsparse package when it is installed; binary targets are written as bytes
  to `--out` or stdout.
- **Metadata migration**: `theme:`, `scheme:` and `layout:` joined the
  metadata keys (typed, jsonable and round-tripped by the canonical writer),
  with unknown-value warnings instead of errors.
- **Examples**: `examples/` is now a categorised catalog (basics,
  presentation, charts, decks, structured) with a whole-tree contract test —
  every example must validate clean and render in all six targets.

## Protocol support and the canonical writer

- Plugins declare the protocol they implement (`Support(min, pinned=…)`); the
  registry refuses a plugin with no support knowledge or one outside this
  build's range, and `mdty plugins list|info` shows the contract.
- The canonical writer re-emits source form (`--to mdty`) so
  parse(write(doc)) == doc; `> theme:`-class metadata keeps a fixed key order.

## Extension layer

- Concept taxonomy (140 concepts), free-form and typed annotations
  (`@ui.icon`, `@css.color(...)`, …), the syntax registry (`mdty.core`,
  `mdty.docs`), embedded content (comments, text, bytes, compression),
  fenced **blocks** with a `key: value` property DSL, and **templates**
  (`extends=` with per-template merge strategies) — all declared by plugins
  through `PluginRegistry`, with `problems()` cross-checks.

## v1.0 scaffold

- Parser for `.mdty` / `.mdtyped` / `.tmd`, the typed table model, sentinels
  (`MISSING`/`UNKNOWN`/`N/A`/`null`/`nan`), metadata, relationships and the
  validation suite; CLI (`parse`, `validate`, `convert`, `to-json`, `to-csv`,
  `info`, `version`) and the first test suites.
