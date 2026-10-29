# Examples

Every document here is a **working `.mdty` file**: it parses, validates clean
(`mdty validate`), and renders. They are organised by what they teach, not by
feature checklists — start in `basics/`, then follow what you need.

**Start at [`presentation/theme-gallery.mdty`](presentation/theme-gallery.mdty)** —
it is the hub: a card per example in this tree, plus the colour tokens, the
full icon and emoji sheets, and a live demo of all five layouts.  Its links
are relative to the file, so render it in place and they keep working:

```bash
mdty convert examples/presentation/theme-gallery.mdty --to html \
  --out examples/presentation/theme-gallery.html
```

Or build **all of them at once** — every example, every target, into a
git-ignored tree you can browse (`examples/_demo/html/…` holds each page next
to its source, so the catalog links work):

```bash
python .setup/scripts/rebuild.py     # html, md, mdty, reveal, json, csv (+ --documents)
.setup/serve-demo.sh                 # build if needed, then serve it on :8798
```

```
mdty validate examples/**/*.mdty            # every example must stay clean
mdty convert examples/charts/kpi-dashboard.mdty --to html --out dashboard.html
mdty convert examples/decks/quarterly-review.mdty --to reveal --out review.reveal.html
mdty convert examples/basics/inventory.mdty --to xlsx --out inventory.xlsx   # needs docsparse
```

| Example | Category | Shows |
|---|---|---|
| [`basics/first-table.mdty`](basics/first-table.mdty) | basics | the smallest complete document: metadata, typed header, sentinels |
| [`basics/inventory.mdty`](basics/inventory.mdty) | basics | every scalar, modifier, array, inline object and sentinel — plus the cell shapes: rich text, multi-line values, dot-path columns, quoting |
| [`basics/relationships.mdty`](basics/relationships.mdty) | basics | templates (`extends`, `merge`), bare-name inheritance, a foreign key, a timeline |
| [`presentation/theme-gallery.mdty`](presentation/theme-gallery.mdty) | presentation | **the hub** — every example linked as a card, all 39 icons, all 116 emoji, the token table, five live layouts, cards and panes |
| [`presentation/team-cards.mdty`](presentation/team-cards.mdty) | presentation | glyph columns, `cards`, `panes`, a `slides` block — page *and* deck from one file |
| [`presentation/avatars.mdty`](presentation/avatars.mdty) | presentation | `@ui.avatar` — the provider chain (row image, Gravatar hash, favicon, DiceBear per entity kind, offline initials) on people, organizations and things |
| [`presentation/high-contrast.mdty`](presentation/high-contrast.mdty) | presentation | `theme: contrast` with a forced dark scheme, values bound to tokens (`@css.color`), a themed timeline |
| [`charts/kpi-dashboard.mdty`](charts/kpi-dashboard.mdty) | charts | a dashboard: KPI cards in a grid, bar/line/donut charts |
| [`decks/quarterly-review.mdty`](decks/quarterly-review.mdty) | decks | a reveal.js deck with speaker notes, fragments and a themed chart |
| [`structured/embeds.mdty`](structured/embeds.mdty) | structured | SVG, Mermaid, image and code payloads — hex, base64, gzip, zlib and zstd bytes inside the document |
| [`structured/nested.mdty`](structured/nested.mdty) | structured | nested values: inline objects, dot-path columns, objects in arrays — and what html/md/csv/json each do with them |
| [`structured/web/simd-crypto-timeline.mdty`](structured/web/simd-crypto-timeline.mdty) | structured | the flagship: 18 rows of typed data → grouped table, badges, legend and an SVG timeline |
| [`bundles/unit-module.mdty`](bundles/unit-module.mdty) | bundles | a design-bundle **module unit**: `Unit`, `Slots`, `Requires` and `Parts` datasets (markup and style live in part files, referenced by sha256), with the prose that explains each section |
| [`bundles/composition.mdty`](bundles/composition.mdty) | bundles | a **template unit**: an ordered `Composition` of modules with JSON slot binds, and one `Content.<slot>` section per input holding its text in an embed fence |
| [`bundles/theme-export.mdty`](bundles/theme-export.mdty) | bundles | a **theme document**: `Colour roles` in light and dark, `Palette`, `Typography`, `Metrics` and `Brand` as typed datasets |

## What each rendering target does with them

| Target | `basics/` | `presentation/` | `charts/` | `decks/` | `structured/` | `bundles/` |
|---|---|---|---|---|---|---|
| `--to html` | tables with check glyphs | themes, cards, panes, layouts | SVG charts, cards, grid | page + deck data | inline SVG, Mermaid fences | typed tables with their prose |
| `--to mdty` | canonical source form (round-trips) | idem | idem | idem | idem | idem |
| `--to md` | docsparse hand-off | idem | idem | idem | embeds as fences / data URIs | tables and embeds |
| `--to reveal` | overview slides | overview slides | overview + charts | the deck | overview slides | overview slides |
| `--to json` / `--to csv` | every cell, sentinels named | idem | idem | idem | embeds as payloads | idem |
| `--to pdf` / `--to docx` / `--to xlsx` | needs docsparse (its `mdty.docsparse` plugin) | idem | idem | idem | idem | idem |

## Conventions

- Each file starts with `%%` comments saying how to render it.
- `examples/_demo/` is **generated** (`python scripts/rebuild.py`) and
  git-ignored: every example in every target, plus the index and manifest.
- **The catalog is a graph**: the gallery renders every example as a linked
  card, this README indexes the same set, and the test suite asserts both —
  a new example without a card (or without a row here) fails the suite.
- Metadata carries `title`/`description`/`count`, so validation catches a
  truncated row set; `count` mismatches are warnings, not noise.
- Examples never use an undeclared concept, block or glyph: if one warns,
  that is a bug in the example (the test suite asserts this).
