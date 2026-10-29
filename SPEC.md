# Typed Markdown (TMD) — Structured Data Syntax Specification

|                |                                                                 |
| -------------- | --------------------------------------------------------------- |
| **Protocol**   | 1.0.0 (document versions `1.0` and `1.0.0` are aliases, §5.1)    |
| **Status**     | Stable                                                           |
| **Revision**   | 2026-09-13                                                       |
| **Extension**  | `.mdty` (canonical) · `.mdtyped` (long form) · `.tmd` (deprecated) |
| **Mimetype**   | `application/x-mdty` (also `application/x-mdtyped`)              |

This document is the **normative** definition of the format. Requirements are
stated with the keywords of §1.1 and name the role they bind (parser,
validator, writer, renderer, plugin). Everything else in this repository — the
reference implementation, its CLI, its examples — is *illustrative*: where one
of them disagrees with this document, this document wins and the other has a
bug.

**Map:** §1 conventions · §2–§7 the language (structure, types, values,
metadata, relationships, comments) · §8 the formal grammar · §9 file format
and canonical form · §10 the extension surface · §11 prompting guidance ·
§12 comparison · §13 open questions · §14 conformance and the error model ·
§15 security · §16 references.

---

## 1. Motivation

CSV is the de-facto way to pass structured data into an LLM prompt, and it is
bad at it:

| CSV problem | Consequence in a prompt |
|---|---|
| No type information | The model must guess whether `30` is an int, a string, or a year; guesses are inconsistent |
| No null semantics | Empty cell = missing? empty string? unknown? The model invents a convention |
| Flat only | No arrays, enums, or nested objects without ad-hoc delimiters (`a;b;c`, JSON-in-cell) |
| No metadata | No place to say what the data is, where it came from, or how many rows to expect |
| One table per file | Related datasets need separate prompts or fragile joins |
| No relationships | Foreign keys are implicit; the model can't see the link |
| Delimiter collisions | Commas inside natural text break parsing and confuse the model |

**TMD (Typed Markdown)** is a structured-data syntax that keeps CSV's
scannable tabular shape but adds a type system, explicit nulls, rich types,
metadata, multi-dataset documents, and relationships — all in syntax that is
valid, readable Markdown.

**Design goals:**

1. **Prompt-native.** A TMD block pasted into a prompt is immediately
   self-describing: the header row *is* the schema.
2. **Typed.** Every column declares its type. The model never has to guess.
3. **Markdown-valid.** Renders as a normal table in any Markdown viewer; no
   custom fences required.
4. **Parseable.** A trivial parser (regex + split) extracts typed rows; no
   state machine needed for the common case.
5. **Richer than CSV, simpler than JSON.** Tabular for the 90% case; nested
   objects and arrays available when needed.
6. **Deterministic file start.** The metadata blockquote at the start of a
   document always carries enum-constrained typed values — `format` and
   `version` — so a parser can identify the format without guessing, plus
   configurable meta (`required`, `count`, …) saying whether the dataset must
   be present. See §5.

### 1.1 Conventions

**Requirement keywords.** MUST, MUST NOT, SHOULD, SHOULD NOT and MAY are to
be interpreted as described in BCP 14 (RFC 2119, RFC 8174) — and only when
written in capitals, as they are throughout this document.

- **MUST / MUST NOT** — an absolute requirement. An implementation that does
  not satisfy one is not TMD 1.0.
- **SHOULD / SHOULD NOT** — the recommended behaviour. An implementation MAY
  differ, but only with a reason it can state; a conforming document MUST NOT
  depend on a SHOULD being ignored.
- **MAY** — genuinely optional.

**Roles.** A requirement binds the role it names. One implementation may hold
several roles, and the reference implementation holds all of them.

| Role | Acts on | Specified by |
|---|---|---|
| **Parser** | bytes → document; reports malformed input | §2–§9 |
| **Validator** | document → findings; never raises on content | §5, §10, §14.1 |
| **Writer** | document → canonical source form | §9.1 |
| **Renderer** (converter) | document → a target format | §10.2–§10.13 |
| **Plugin** | declarations: concepts, syntaxes, blocks, converters, resources | §10 |
| **Registry** | the indexes those declarations compose into | §10.4 |

**Terminology.** *Document*, *dataset*, *column*, *row*, *cell*, *type
expression*, *literal*, *sentinel*, *annotation*, *block*, *template*,
*embed*, *syntax* and *converter* (or *target*) carry the meanings given where
they are introduced; §8.2 defines a production for each.

**Grammar notation (§8).** Productions are written `name := …`; `|` separates
alternatives; `?`, `*` and `+` mean optional, zero-or-more and one-or-more;
`'…'` is a literal character sequence; `-` is set subtraction. Terminals are
defined once, in §8.2, and are never redefined by an example.

**Examples are illustrative** unless a sentence says otherwise. `mdty …`
invocations document the reference CLI, not the protocol.

### 1.2 Character model

- A document is **UTF-8** (RFC 3629) text. A parser MUST read it as UTF-8 and
  MUST tolerate a leading byte-order mark (`U+FEFF`) without letting it change
  what the first line means.
- Line breaks are **LF** (`U+000A`) or **CRLF** (`U+000D U+000A`); both MUST
  be accepted. A parser SHOULD also treat a lone `CR` as a line break (the
  reference inherits `splitlines` from its host language).
- No further preprocessing is permitted: no tab expansion (a tab is ordinary
  whitespace), no Unicode normalisation, no case folding, no entity decoding.
- **Matching is exact.** Sentinel literals, scalar keywords and the enum
  alternatives of `format`/`version` are case-sensitive (§3.4); column names,
  dataset names, keys and ids are compared byte-wise, never
  case-insensitively.
- A missing final newline is not an error, and a trailing newline carries no
  meaning.
- Structural keys and ids are ASCII; *data* — cell text, metadata values,
  descriptions, block bodies — is arbitrary UTF-8 and MUST NOT be restricted
  by an implementation.

---

## 2. Document Structure

A document is an optional **frontmatter** block (§9.3) followed by a sequence
of items: **datasets**, **template declarations** and prose (blank lines,
comments, headings, paragraphs). Only datasets and template declarations
carry meaning, and a document may hold any number of either.

Each dataset is:

```
[metadata blockquote]        (optional, repeatable — §5.2)
# Dataset Name               (required)
[description lines]          (optional: `- ` lines before the table)
| typed header row |         (required)
| separator row   |          (SHOULD be present — see below)
| data rows       |          (zero or more)
[blocks and embeds]          (optional — §10.3, §10.5)
```

```tmd
# Contacts

| id: int | name: str | email: str? | active: bool |
|---------|-----------|-------------|--------------|
| 1       | Alice     | a@b.com     | true         |
| 2       | Bob       | null        | false        |
```

**Dataset header.** A line whose first non-space characters are `#` plus a
single space opens a dataset; the name is the rest of the line, trimmed, and
MUST be non-empty. A line that is not `'# '` followed by a name — a bare `#`,
`##` and deeper headings, `#Name` — is **prose** and MUST NOT open a dataset,
which means a table written under a `##` heading still belongs to the dataset
above it: use `#` for every dataset. Names SHOULD be unique within a document
(foreign keys resolve by name, §6) and MUST be non-empty.

**Header row.** `| ColumnName: Type | … |` — the schema (§3). A column name
MUST be non-empty and MUST NOT contain `|`, `:` or a line break; names MUST
be unique within the dataset. Every cell MUST declare a type unless a
template supplies one (§10.6), in which case the cell may be a bare name.

**Separator row.** The Markdown separator (`|---|`, `:---:`, …) carries no
data and no alignment meaning. A **document** SHOULD carry it directly after
the header row, because that is what makes the table render as a table in any
Markdown viewer (design goal 3 of §1); a **writer** MUST emit it (§9.1); and a
**parser** MUST accept a table that omits it. A separator-shaped row anywhere
else is ordinary data — never a separator.

**Data rows.** One record per row, positional against the header (§3.3). A
row MUST be framed by an unescaped `|` at both ends and MUST have exactly as
many cells as the header has columns; a parser MUST report either violation
as a parse error rather than guess at the author's intent.

**Description lines.** A run of `- ` lines directly after the header
documents the dataset. They are prose (they render as the Markdown list they
look like) and carry no data.

**Ordering.** A dataset's table follows its header and precedes its fences;
blocks and embeds attach to the dataset *in force* — the most recently opened
one. A table row, or any other fenced content, before the first dataset
header is a parse error.

**Prose is ignored.** Everything else encountered between items — headings,
paragraphs, lists, unknown lines — MUST be skipped by a parser, because a
`.mdty` file is also a valid Markdown file (§9). Prose inside a table row is
data (§4.6), not prose.

**One file.** Metadata, datasets, templates, blocks and embeds all live in
the one document: nothing is referenced from outside it.

---

## 3. Type System

### 3.1 Scalar types

| Type | Meaning | Example literal |
|---|---|---|
| `str` | UTF-8 string | `Alice` |
| `int` | Integer — at least the signed 64-bit range (§3.4) | `42`, `-7` |
| `float` | IEEE-754 double | `3.14`, `1e9` |
| `bool` | Boolean | `true`, `false` |
| `date` | ISO-8601 date | `2026-09-06` |
| `datetime` | ISO-8601 datetime | `2026-09-06T14:30:00Z` |
| `time` | ISO-8601 time | `14:30:00` |
| `uuid` | UUID | `9f8c...` |
| `url` | Absolute URL | `https://example.com/x` |
| `email` | Email address | `a@b.com` |
| `json` | Arbitrary JSON value | `{"a": 1}` |

### 3.2 Type modifiers

| Modifier | Syntax | Meaning |
|---|---|---|
| Optional | `T?` | Value may be `null` (explicit) or `MISSING` (empty cell) |
| Array | `T[]` | Comma-separated list of `T` |
| Enum | `enum(a\|b\|c)` | One of the listed literals |
| Default | `T = v` | Value used when cell is empty |
| Constraint | `T [min..max]` | Numeric range (inclusive) |
| Constraint | `T [regex]` | Must match regex — the brackets **delimit a whole pattern** |
| Description | `T "text"` | Human description of the column |
| Relationship | `T -> Table.column` | Foreign key — the values are keys of another dataset (§6) |

Modifiers compose left-to-right — the order above is the canonical order, and
a writer emits exactly it — but a parser MAY accept them in any order. A
modifier MUST NOT appear twice: `int??` and `str[][]` are parse errors, not
silent no-ops (§8.3).

```
int? [0..150] "age in years"      str[] "tags"      enum(pending\|done\|failed)?
```

The regex brackets are delimiters around a *complete* pattern, so a pattern
that itself needs a character class nests: `str [[a-z0-9-]+]` is the regex
`[a-z0-9-]+`, matched with `fullmatch` against the whole cell. (The
alternative — class brackets that sometimes delimit — would give the same
syntax two meanings, which is exactly what the lexical rules of §4.6 exist to
prevent.)

### 3.3 Nested objects

Two equivalent forms:

**Inline object type** — for small, single-column nesting:

```tmd
| name: str | address: {city: str, zip: str} |
|-----------|----------------------------------|
| Alice     | {city: NYC, zip: 10001}          |
```

**Dot-path columns** — for tabular nesting (each path is a column):

```tmd
| name: str | address.city: str | address.zip: str |
|-----------|-------------------|------------------|
| Alice     | NYC               | 10001            |
```

Dot-path columns are the recommended form: they stay tabular, sortable, and
parseable with the same row-splitting logic. Inline objects are for values
that are genuinely atomic (a single JSON blob).

**Nesting deeper, and nesting in arrays.** An inline object may itself nest
(`{region: {code: str, zone: int}}`) and an array may hold objects
(`{lat: float, lon: float}[]`).  Element splitting is brace-aware, so
`{lat: 1, lon: 2}, {lat: 3, lon: 4}` is two elements and a `json[]` cell keeps
the commas inside its literal.

**How a renderer shows a structure.** A structure is *data*, not a string: no
conforming renderer dumps raw JSON into a cell a human is meant to read.

| Target | An inline object becomes | An array of objects becomes |
|---|---|---|
| `html` | inline `key: value` pairs, keys quiet, values rendered by the normal cell rules (to any depth) | one pair-group per element |
| `md` | `region: code: eu-central, zone: 1` | `({lat: 1, lon: 2}, {lat: 3, lon: 4})` — braced, so elements stay apart |
| `csv` | **flattened dotted columns** (`host.region.code`) — a spreadsheet has no nesting | one JSON cell: a list is not a set of columns |
| `json` | the object it is | an array of objects |
| `mdty` | the source form | quoted elements (they contain commas) |

Flattening keeps the author's field order first (the declared order), then any
extra key the data carries, first seen first.

### 3.4 Literal grammars and canonical forms

§3.1 names the scalars; this section fixes what their literals look like. For
each scalar: what a **parser MUST accept**, what a **writer emits**, and what
must be rejected. The accepted set is a superset of the canonical set, so a
reader is never stricter than a writer.

| Scalar | A parser MUST accept | Canonical form | MUST reject |
|---|---|---|---|
| `str` | any text (§4.6 fixes quoting and escapes) | as written, escaped, quoted when ambiguous | — |
| `int` | an optionally signed decimal integer; at least the signed 64-bit range | digits, no `+`, no separators | fractions, exponents, anything non-decimal |
| `float` | a decimal number with optional fraction and exponent; `inf`/`nan` (host spellings) | shortest round-trip form | a malformed number (`1.2.3`) |
| `bool` | `true` `false` `True` `False` `1` `0` `yes` `no` — exactly these, case-sensitive | `true` / `false` | any other spelling (`TRUE`, `Y`, `n`) |
| `date` | ISO 8601 calendar date in extended form (`YYYY-MM-DD`) | `YYYY-MM-DD` | a date that does not exist (`2026-02-30`) |
| `datetime` | ISO 8601 / RFC 3339: `T` or space, optional seconds, optional fraction, `Z` or `±HH:MM` offset, or no offset at all | `YYYY-MM-DDTHH:MM:SS[.ffffff][±HH:MM]` | an impossible instant |
| `time` | ISO 8601 time: `HH:MM[:SS[.ffffff]][±HH:MM]` | `HH:MM:SS[.ffffff]` | `25:00`, `12:60` |
| `uuid` | the RFC 9562 hex form, case-insensitive | lower-case `8-4-4-4-12` | a wrongly-sized or non-hex id |
| `url` | an absolute URL: a scheme **and** an authority (`https://host/x`, `ftp://host`) | as written | a relative reference (`/x`), a bare host, `mailto:` (use `email`) |
| `email` | an RFC 5322 addr-spec, SMTPUTF8 enabled | the normalized address | an address that does not parse |
| `json` | one complete RFC 8259 value; parsers SHOULD reject the non-standard `NaN`/`Infinity` tokens | compact JSON | a partial value, trailing content |

Consequences worth stating plainly:

- **The accepted set is a superset.** A parser MUST accept every canonical
  form and MUST reject what the type cannot represent, but it MAY accept more:
  the reference, for instance, accepts `1_000` for `int`, `20260906` for
  `date` and `urn:uuid:…` for `uuid`, all of which it would never write.
- **Normalisation is visible.** An `email` value is returned in normalized
  form (the domain case-folded, non-ASCII domains IDNA-encoded), so a
  consumer MUST compare per type — not by string equality against the source
  text. `url`, by contrast, is returned exactly as written.
- **Sentinel literals are recognised first** (§4.1): `null`, `UNKNOWN`, `N/A`
  and the empty cell never reach a scalar parser, and the `nan` token is a
  `float` value, not a sentinel (§4.5).
- **Limits.** `int` is not bounded by the protocol: an implementation MUST
  cover the signed 64-bit range and MAY go wider. A parser SHOULD refuse
  absurd input early (a cell of 10 MB of digits is a bug in the producer, and
  the reference is documented to allocate what it is given).

### 3.5 Rich text in `str` cells

A `str` cell MAY carry a small, non-nesting inline subset — it is what keeps
a prose column readable in the source *and* renders as markup in the targets
that support it:

| Source | Meaning | Target behaviour |
|---|---|---|
| `*em*` | emphasis | `html` → `<em>`, `md` → `*em*`, others plain text |
| `**strong**` | strong emphasis | `html` → `<strong>` |
| `` `code` `` | code span | `html` → `<code>` |
| `[text](url)` | link | `html` → `<a href>` **only** for `http`, `https`, `mailto`; anything else renders as literal text |

- **Rich text is a renderer concern; the data never changes.** A parser
  returns the source text (markers included); a renderer interprets it. Two
  renderers MAY disagree on how much they interpret — the subset above is
  what an HTML renderer MUST support.
- **Never a safety hole.** Renderers MUST escape the text they emit and MUST
  refuse any link scheme outside the three listed. That is what makes the
  subset usable on documents that came from a model: it cannot introduce raw
  markup or a `javascript:` URL. (A cell is *data*; a renderer that emits it
  without escaping is the bug, not the document.)
- **Unmarked text is literal.** Unterminated or unsupported markers stay as
  written, and nesting is not defined: `**a *b* c**` renders as text (an
  implementation MAY parse more, but MUST NOT let a marker escape its cell).

---

## 4. Values & Literals

### 4.1 Null & sentinel semantics (explicit, unlike CSV)

| Cell content | Python value | Meaning |
|---|---|---|
| `null` | `None` | Explicit null — value is known to be absent (column must be `T?`) |
| *(empty cell)* | `MISSING` | Not provided — no information; default if `T = v`; error if column is not `T?` |
| `""` | `""` | Empty string (valid for `str`, distinct from null) |
| `"quoted"` | `"quoted"` | Literal value with leading/trailing spaces preserved |

The empty cell is **not** `None` — it is the `MISSING` sentinel (§4.5).

### 4.2 Arrays

Comma-separated within the cell. Elements may be quoted if they contain
commas: `"a, b", c`. Empty array is `[]`.

```tmd
| tags: str[] |
|-------------|
| vip,team    |
| []          |
```

### 4.3 Multi-line values

A cell may span lines when wrapped in backticks. The value is the text
between the backticks, newlines preserved:

```tmd
| name: str | notes: str |
|-----------|------------|
| Alice     | `line one
line two`  |
```

### 4.4 Escaping

| Escape | Result |
|---|---|
| `\|` | Literal pipe (inside a cell) |
| `\\` | Literal backslash |
| `` \` `` | Literal backtick |
| `\n` | Newline (in single-line cells) |

### 4.5 Sentinels (Pythonic)

TMD defines a small vocabulary of **sentinel literals** — values that carry
meaning beyond the data itself. They follow the Python sentinel pattern:
module-level singletons, compared with `is`, never conflated with `None`.

| Literal | Python | Meaning |
|---|---|---|
| `null` | `None` | Known absent — the value does not exist |
| `MISSING` | `MISSING = object()` | Not provided — the cell was left empty |
| `UNKNOWN` | `UNKNOWN = object()` | Exists, but the value is not known |
| `N/A` | `NA = object()` | Not applicable to this row |
| `nan` | `float("nan")` | Not a number (float domain only; a value, not a sentinel) |

**The core rule: `None` is a value, not an absence marker.** This mirrors
Python's own convention — `inspect.Parameter.empty`, `dataclasses.MISSING`,
and `typing`'s `...` exist precisely because `None` is a legitimate value
that callers may want to pass. In TMD:

- `null` means *"we know this is null"* (e.g. a contact with no email).
- an empty cell means *"no data was provided"* (e.g. the model skipped it).

A parser MUST return the `MISSING` sentinel for empty cells, never `None`, so
downstream code can distinguish the two. Reference-parser sketch:

```python
# Pythonic sentinels: singletons, `is`-comparable, never `None`
MISSING = object()  # cell absent — no information
UNKNOWN = object()  # value exists but not known
NA = object()  # not applicable to this row


def parse_cell(raw: str, type_: str) -> object:
    if raw == "null":
        return None
    if raw == "":
        return MISSING
    if raw == "UNKNOWN":
        return UNKNOWN
    if raw == "N/A":
        return NA
    # ... type dispatch ...
```

**Defaults interact with sentinels.** `T = v` applies only to `MISSING`
(empty cell), never to `null`:

| Cell | Column `int = 0` | Result |
|---|---|---|
| *(empty)* | `int = 0` | `0` (default applied) |
| `null` | `int = 0` | `None` (default NOT applied) |

This is exactly `def f(x=MISSING): x = 0 if x is MISSING else x` — the
default fires only when the argument was not provided.

### 4.6 Lexical rules

How a row becomes cells, and how a cell becomes a value — the layer every
other §4 rule sits on.

**Row framing.** A table row MUST start and end with an unescaped `|`. Cells
are the text between unescaped `|` characters; a row MUST have exactly as
many cells as the dataset has columns. A parser MUST NOT repair a row —
neither by dropping text after a missing final `|` nor by padding a short row
— and MUST report the row as a parse error instead.

**Cell trimming.** Leading and trailing whitespace around a cell's payload is
not part of its value: `|  Alice  |` and `| Alice |` are the same cell. The
way to keep leading or trailing spaces in a `str` value is to quote it —
`"  Alice  "` — and a backtick cell keeps its interior spacing by definition.

**Escapes.** Escape sequences are processed **exactly once per cell**, before
any other interpretation (before sentinel matching, type dispatch, array
splitting or JSON parsing), and likewise on the type expression of a header
cell:

| Sequence | Becomes |
|---|---|
| `\|` | a literal `|` |
| `\\` | a literal `\` |
| `` \` `` | a literal `` ` `` |
| `\n` | a newline |

Anything else after a backslash is **not** an escape: both characters stay as
written (`\q` is backslash + `q`). This is why `enum(a\|b)` in a header cell is
the enum `a|b` (§3.2), and why a backslash in data survives a round trip.

**Backtick cells.** A cell whose trimmed text both starts and ends with `` ` ``
is a *backtick cell*: the backticks are quoting, not content.

- For a `str` (or untyped) column the content is the **literal value** — no
  sentinel matching, no trimming — which is how a cell says "this text is
  text, `null` is not a sentinel here".
- For every other column the backticks are **transparent**: the content is
  parsed by the declared type as usual (`` `2013` `` in an `int` column is the
  number 2013).
- A data row containing an **odd** number of unescaped backticks continues on
  the following line(s) until the count balances; the joined text is the cell
  (newlines preserved). An unbalanced row at end of input is a parse error.
  Only data rows may span lines: a header row and a fence must be complete on
  their own line.

**Arrays.** An array cell is split on unescaped commas that are **not**
inside `{…}`, `[…]` or `"…"`. Every element is then trimmed and parsed by the
array's element type, so an element may be a sentinel, a quoted string, an
inline object or a nested JSON value, and commas that belong to an element
(nested objects, arrays, quoted text) never split it. `[]` — the whole cell,
trimmed — is the empty array; a trailing comma is an empty element, which in
a required element type is the same error an empty cell is.

**Inline objects.** An inline-object cell is `{key: value, …}`. Keys MUST be
declared by the inline type and MUST NOT repeat; each value is parsed by its
field's type, at any depth. The parsed value carries the fields the cell
wrote: a declared field the cell omits is *absent* from the object (it is not
`MISSING` — `{city: NYC}` yields an object without a `zip` key, not one with
`zip: MISSING`), and a key the type does not declare is a parse error.

**Matching.** Sentinel literals and scalar keywords are matched exactly as
written in §4.5 and §3.4 — `null` is `null`, `MISSING` is `MISSING`, and
neither is the word with different capitalisation.

---

## 5. Metadata

A blockquote immediately before a dataset header carries metadata. Keys are
`key: value` lines; unknown keys are allowed (forward-compatible).

```tmd
> format: mdty
> version: 1.0
> description: Contacts exported for the Q3 campaign
> source: capsulecrm export 2026-09-01
> count: 2
> required: true
> schema: https://example.com/schemas/contact.mdty
> theme: default
> layout: wide
> template: contact

# Contacts
...
```

(`theme` selects a palette and `scheme` its light/dark side — §10.7; `layout`
selects the page container — §10.10; `template` names the template the
dataset extends — §10.6. Note that `#` is **not** a comment here: `#`
comments exist only inside block bodies (§7), so everything after a `#` in a
metadata line would be part of the value.)

### 5.1 Deterministic file start

The first metadata blockquote of a document MUST start with two
enum-constrained typed keys so a parser can identify the format without
guessing:

| Key | Allowed values (enum) | Meaning |
|---|---|---|
| `format` | `mdty` \| `mdtyped` \| `tmd` | File format; `tmd` is a deprecated alias for `mdty` |
| `version` | `1.0` \| `1.0.0` | Spec version the file conforms to |

A validator MUST report a `format`/`version` value outside these enums as an
**error** — the document's claim about itself is false — and SHOULD warn when
the first metadata blockquote omits either. A document with no metadata
blockquote at all is a legal snippet (§2) and is not warned about; the two
keys are equally optional in the frontmatter variant (§9.3). `1.0` and `1.0.0`
are the same protocol version (§10.4) and a 1.0 implementation MUST accept
both. A later revision adds an alternative; it never redefines these two.

### 5.2 Blockquote and key rules

- A metadata line is a line whose first non-space characters are `>` followed
  by a **space**; the rest of the line is the metadata line. `>x` is prose,
  not metadata.
- A metadata line MUST be either `key: value` or a single annotation
  (`@concept(…)`, §10.1). A `> ` blockquote line that is neither is **prose**
  and MUST be ignored — a stray `> quote` in a Markdown document is not a
  metadata key.
- All `> ` lines between two dataset headers belong to the **next** dataset,
  even when blank lines, comments or prose lines sit between them. Metadata
  blockquotes may also appear between the header and the table, where they
  refine it.
- **Collisions resolve last-wins, per key.** Two blockquotes for one dataset,
  or the same key twice in one blockquote, take the value that was read most
  recently; annotations concatenate in document order (and a dataset that
  extends a template merges with the template's annotations, §10.6).
- A key is a bare identifier (`[A-Za-z][A-Za-z0-9_-]*` SHOULD be used; the
  reference accepts any non-empty text without `:`). **Unknown keys are
  legal** and MUST be preserved by a writer — that is what makes the metadata
  block forward-compatible.
- A key used by the protocol is **typed**, and validation reports a value that
  does not fit its type:

  | Key | Type | Meaning | Bad value | Missing (§5.1) |
  |---|---|---|---|---|
  | `format` | `mdty` \| `mdtyped` \| `tmd` | File format; `tmd` is a deprecated alias | **error** | warning |
  | `version` | `1.0` \| `1.0.0` | Spec revision the file conforms to | **error** | warning |
  | `description` | `str` | What the dataset is | — | — |
  | `source` | `str` | Where the data came from | — | — |
  | `count` | non-negative decimal integer | Expected number of rows; a mismatch is a warning — it catches truncated prompt output | warning (value kept) | — |
  | `schema` | `url` (§3.4) | Canonical schema URL (never dereferenced) | — | — |
  | `generated` | `str` | When and how the file was generated | — | — |
  | `required` | `true` \| `1` \| `yes` / `false` \| `0` \| `no`, case-insensitive | Whether the dataset must be present | warning (value kept) | — |
  | `template` | a declared template name | The template this dataset extends (§10.6) | parse error | — |
  | `theme` | a provided theme id | Palette to render with (§10.7) | warning (renderer falls back) | — |
  | `scheme` | `auto` \| `light` \| `dark` | Which side of the theme to prefer | warning | — |
  | `layout` | a provided layout id | Page container (§10.10) | warning (renderer falls back) | — |

  The distinction is deliberate: a *present but wrong* enum value makes the
  document's own claim false and is an error, while a soft presentation hint
  (a theme this build does not ship) is a warning and never stops a load. A
  value the table calls a warning is **kept**, too: the writer re-emits it, so
  validation reports the problem without deciding to destroy the author's
  text (a tool that normalises it away silently would have changed data it
  does not own).

---

## 6. Relationships

A column may declare a foreign key with `-> Table.column`:

```tmd
# Organizations

| id: int | name: str | domain: str |
|---------|-----------|------------|
| 1       | Acme      | acme.com   |

# Contacts

| id: int | name: str | org_id: int -> Organizations.id |
|---------|-----------|----------------------------------|
| 1       | Alice     | 1                                |
```

The arrow tells the model (and the parser) that `org_id` values reference
rows in `Organizations`. The rules:

- The target resolves **by name**: `Table` is a dataset name in the same
  document, `column` a column name in that dataset. Names are compared
  exactly (§1.2), and a dataset name that is declared twice makes the
  reference ambiguous — validation reports it.
- A target that does not resolve — no such dataset, or no such column — is a
  **validation error** (`error`, not `warning`: the document claims a link
  that does not exist).
- Every non-sentinel value of the column MUST exist in the referenced column,
  or the row is a validation error. `null`, `UNKNOWN`, `N/A` and an empty
  cell are exempt — "no link" is not a broken link.
- Referential integrity is checked by the **validator**, not the parser: a
  document with a dangling key parses, and a parser MUST NOT enforce it.
  (Prompt-producing models are the main source of TMD; refusing to load their
  output because one key dangles would make the format useless exactly where
  it matters.)
- A referenced column SHOULD be unique in its dataset, since the reference is
  by value; the protocol does not require it, and the check is value-based
  either way.

---

## 7. Comments

Comments are **structural**: they are recognised only where the parser looks
at line *structure* — the document body, metadata lines, block bodies — and
never inside data. A cell, an embed payload or a block property value
containing `%%` or `<!--` is data, unchanged.

| Form | Scope | Notes |
|---|---|---|
| `%% …` | start of a line, to end of line | The whole line is the comment: one marker, no closing. `a %% b` is text. |
| `<!-- … -->` | start of a line; may span lines | May open and close on the same line. It MUST be closed — a marker still open at end of input is a **parse error**, because otherwise everything after it would be silently discarded. |
| `# …` | block bodies only | The line comment inside a fenced block's property list. At document level `#` starts a dataset (§2) or is prose — never a comment. |

Comments disappear from the parsed document: no target renders them, and a
canonical writer does not reproduce them (§9.1). They are the one part of a
source file that is guidance for readers rather than data.

```tmd
%% Guidance for the model — ignore this line.
<!-- Fill every row.
     Use null for unknown values. -->

# Contacts
<!-- Counts are verified downstream. -->

| name: str | age: int |
|-----------|----------|
| Alice     | 30       |

```timeline
# markdown-friendly comment inside a block body
x: year
```
```

---

## 8. Grammar

This is the normative grammar. §8.1 gives the productions, §8.2 the
terminals, and §8.3 the well-formedness rules a context-free grammar cannot
state — a parser MUST reject a document that violates any of them.

### 8.1 Productions

```
document      := frontmatter? line*
frontmatter   := '---' line-break frontmatter-line* '---' line-break
line          := blank | comment | prose | metadata-line | dataset-header
               | description-line | table-row | fence

blank         := ws
comment       := ws '%%' text
               | ws '<!--' text [ '-->' ]                       # must close (§7)
prose         := any line not matched by another production

metadata-line := ws '>' ' ' ( key ':' value | annotation )
dataset-header:= ws '# ' name
description-line := ws '- ' text

table-row     := header-row | separator-row | data-row
header-row    := '|' col ( '|' col )* '|' ws
col           := name [ ':' type ]                              # bare name: inherit (§10.6)
separator-row := '|' ( ws [ ':' ] '-'{3,} [ ':' ] ws '|' )+ ws  # only after the header (§2)
data-row      := '|' cell ( '|' cell )* '|' ws                 # cell count = column count (§8.3)

cell          := { char - unescaped-pipe - line-break | escaped | quoted | backtick }

fence         := fence-mark info line-break body fence-close
fence-mark    := '```' '`'*                                     # ≥3 backticks
fence-close   := '`'{n,} ws                                     # n ≥ the opening run, nothing else on the line
info          := block-id | embed-info | template-info
property      := key ':' value
embed-info    := 'embed' '(' syntax-id ( ',' embed-arg )* ')'
template-info := 'template' '(' name ( ',' template-arg )* ')'
template-line := coldef | annotation | comment
coldef        := name ':' type | name                           # bare: inherit from `extends=`
```

Type expressions (§3, §10.1, §10.5) — modifiers compose left-to-right and a
modifier MUST NOT repeat:

```
type          := scalar modifier* | inline-object modifier* | embed-type modifier*
scalar        := 'str' | 'int' | 'float' | 'bool' | 'date' | 'datetime'
               | 'time' | 'uuid' | 'url' | 'email' | 'json'
inline-object := '{' [ field ( ',' field )* ] '}'
field         := name ':' type
embed-type    := 'embed' '(' syntax-id ( ',' embed-arg )* ')'    # no '[]' — one payload per cell
embed-arg     := 'encoding' '=' ( 'text' | 'base64' | 'hex' )
               | 'compression' '=' ( 'none' | 'gzip' | 'zlib' | 'zstd' )
modifier      := '?' | '[]' | enum-mod | default-mod | constraint-mod
               | description-mod | fk-mod | annotation
enum-mod      := 'enum' '(' enum-alt ( '\|' enum-alt )* ')'
default-mod   := '=' literal
constraint-mod:= '[' range ']' | '[' regex ']'
range         := number '..' number
description-mod := '"' text '"'
fk-mod        := '->' name '.' name

annotation    := '@' concept-id [ '(' [ arg ( ',' arg )* ] ')' ]
arg           := key [ '=' value ]                              # a bare key is a flag
```

### 8.2 Terminals

| Terminal | Definition |
|---|---|
| `line-break` | `U+000A` or `U+000D U+000A` (§1.2) |
| `ws` | spaces and tabs |
| `text` | any characters up to the line break (for `%%` comments, `- ` description lines, quoted strings) |
| `name` | one or more non-blank characters that contain no `'|'`, no `':'` and no line break; implementations SHOULD use `[A-Za-z_][A-Za-z0-9_-]*` |
| `key` | as `name` (metadata keys, block properties, annotation arguments) |
| `value` | the rest of the line, trimmed (metadata, block properties) |
| `literal` | the canonical form of the type's scalar (§3.4) |
| `number` | `[+-]?` digits with an optional fraction, per §3.4 |
| `regex` | any text that is a valid regular expression in the host language, delimited by `'[' … ']'` (§3.2) |
| `enum-alt` | an enum alternative: no `'|'` (escape it, §4.6), no `')'` |
| `sentinel` | `'null'` \| `'MISSING'` \| `'UNKNOWN'` \| `'N/A'` \| `'nan'` (exact, §4.5) |
| `escaped` | `'\\'` followed by `'|'`, `'\\'`, `` '`' `` or `'n'`; any other backslash is literal text (§4.6) |
| `quoted` | `'"'` … `'"'` (§4.1) |
| `backtick` | `` '`' `` … `` '`' ``, possibly spanning lines (§4.6) |
| `concept-id` | lowercase dotted id: `[a-z][a-z0-9-]*( \'.\' [a-z][a-z0-9-]* )*` |
| `syntax-id` | `[a-z][a-z0-9-]*` |
| `block-id` | `[a-z][a-z0-9-]*( \'.\' [a-z][a-z0-9-]* )*` |
| `unescaped-pipe` | `'|'` not preceded by `'\\'` |

The set difference matters: `literal` and `text` are *data* (arbitrary UTF-8,
§1.2); `name`, `key`, `syntax-id`, `block-id`, `concept-id` and the enum
spellings are *structure* (ASCII).

### 8.3 Well-formedness

A parser MUST enforce these; each is a parse error, not a warning:

1. A data row's cell count equals the dataset's column count, and every row
   is framed by unescaped `|` at both ends (§2, §4.6).
2. A table row, an embed or a block before the first dataset header is an
   error. Template declarations are the one fence allowed before a dataset.
3. Column names are non-empty and unique within their dataset; the
   `ColumnName: Type` split is the **first** `:`, so a name may not contain
   one.
4. A template is declared before use, its name is unique, an inherited name
   resolves, and a `merge=` value is one of the four strategies (§10.6).
5. A fenced block is closed, an embed's fence says `embed(<syntax-id>…)`, and
   a block's fence says a `block-id` (§10.3, §10.5).
6. A block body line is `key: value` and a key does not repeat in one block
   (§10.3).
7. A data row's unescaped backticks balance by the end of the document, a
   comment is closed, and a fence is closed (§4.6, §7).
8. A frontmatter block is closed and stands on the first line (§9.3).

Everything the grammar rejects is a **parse error**; everything a document
*claims* — an enum value, a range, a foreign key — is a **validation finding**
(§14.1). The two layers never swap roles.

The grammar is **closed at the data level and open at the extension level**:
scalars, modifiers, sentinels, comments and the `embed`/`template`/`@`
primitives are fixed (they change meaning, so they are versioned), while
annotations, block types, syntaxes and converters are *declared* — adding one
is additive and never breaks a v1.0 document (§10).

---

## 9. File Format

- **Encoding:** UTF-8, with the byte-order-mark, line-break and
  exact-matching rules of §1.2.
- **Canonical extension:** `.mdty`; **long form:** `.mdtyped`; `.tmd` is a
  deprecated alias (parsers MUST accept it, writers MUST NOT emit it). MIME
  type: `application/x-mdty` (also `application/x-mdtyped`).
- **Markdown compatibility:** a `.mdty` file IS valid Markdown; the only
  non-Markdown content is the type information in header cells, which renders
  as plain text. A writer that emits the separator row (§2) keeps that
  property for every table it writes.
- **Frontmatter variant:** a `.md` (or `.mdty`) file may declare its metadata
  as a frontmatter block instead of a blockquote (§9.3).

### 9.1 Canonical form (writers)

`mdty convert --to mdty` writes a document back out in canonical source form;
parsing the output yields the same document (comments excepted — they are
guidance for readers, not data). The reference writer
(`bdutils_mdtyparse.language.writer.write_document`) fixes the details so that two
equivalent documents serialise identically:

- the metadata blockquote comes first, with keys in a fixed order
  (`format`, `version`, `description`, `source`, `count`, `schema`,
  `generated`, `required`, `template`, `theme`, `scheme`, `layout`), then
  unknown keys sorted, then annotations — and it starts the file when the
  first dataset has one;
- template declarations are written before the datasets that use them;
- a column a template supplied verbatim is written as a **bare name** again
  (`Column.inherited`), so re-parsing inherits the same definition and the
  same `origin`;
- cells: `''` / `null` / `UNKNOWN` / `N/A` for the sentinels (§4.1), `true` /
  `false`, `repr` for floats, ISO 8601 for dates and times; strings are
  escaped in place and **quoted** exactly when they are otherwise ambiguous
  (padding, sentinel-looking text, edge quotes, newlines — written as the
  single-line `\n` escape of §4.4);
- arrays render comma-separated with elements quoted when they contain a
  comma; inline objects as `{field: value, …}`;
- the `|` separators of an `enum(...)` type are escaped (`enum(x86\|arm)`),
  because a type expression is written inside a table row (§4.2);
- `.tmd` is never emitted.

### 9.2 Round-trip and determinism

Three guarantees separate a canonical writer from a pretty-printer:

1. **Lossless.** Parsing a writer's output MUST yield the same document:
   same datasets in order (name, description, metadata including unknown keys
   and annotations), same columns in order (name, resolved type expression,
   template origin, inherited flag) and same rows (values, sentinels,
   embedded payloads), same templates, blocks and embeds. The **only**
   permitted loss is comments (§7) — they are guidance for readers, not data.
2. **Fixed point.** Canonical output MUST validate clean, and writing it out
   again MUST be byte-identical. If the first write was canonical, the second
   has nothing left to normalise.
3. **Deterministic.** The same document and the same registry MUST produce
   byte-identical output — regardless of mapping iteration order, hash seeds,
   locale or wall-clock time. No writer may emit the current date, a host
   path, a random id or a process-local ordering choice.

Sentinels survive the trip by **identity**, not by spelling: `MISSING` is
written as the empty cell, `None` as `null`, `UNKNOWN` as `UNKNOWN`, `NA` as
`N/A`, and a reader gets those sentinels back as the same singletons (§4.5).

**The `md` target and `--keep-types`.** `mdty convert --to md` is the
renderer hand-off, not the canonical form: it writes each section's `# <name>`
heading, its lead-in (description lines as a list) and its **prose verbatim, in
document order around the table**, then each column's *label*, renders
`@ui.check` booleans as `&#10003;`/blank, empties the sentinel cells and
flattens rich text — a document a browser or a PDF converter renders, which
is deliberately **not** a `mdty` document (its cells need not re-parse). With
`--keep-types` the same target writes the schema-bearing form instead: the
metadata block (§5), `# <dataset>` headings and the canonical typed header
row and cells (`write_metadata`/`write_column`/`write_cell`, §9.1), so the
output re-parses to the **same datasets** — names, descriptions, columns
(types, ranges, enums, labels, annotations) and rows. Blocks, templates,
includes and comments are carried by neither form; embeds travel as fenced
blocks of their own syntax or data-URI images (renderable both ways).

### 9.3 Frontmatter

The blockquote form is canonical, but a file may carry the same metadata as a
frontmatter block, which is what a tool that already speaks "YAML front
matter" needs to embed TMD content:

```markdown
---
format: mdty
version: 1.0
required: true
---

# Contacts
…
```

The rules are exact, because this is where an implementation is most tempted
to guess:

- The block opens on the **first line** of the file — `---` after the optional
  BOM (§1.2) — and closes at the next line that is exactly `---`. An
  unterminated block is a parse error.
- A frontmatter line is read with the **same grammar as a metadata line**
  (§5.2): `key: value` or an annotation. There is no second dialect.
- **No YAML is interpreted.** Values are taken literally after trimming: no
  quoting, no nesting, no anchors, no lists, no multi-line scalars, no
  escaping. `format: "mdty"` sets the value `"mdty"` — seven characters,
  quotes included — which is not an enum alternative and is therefore
  reported as an invalid `format`.
- A line that is neither `key: value` nor an annotation is ignored, exactly as
  it would be in a blockquote; a YAML document that happens to sit in
  frontmatter survives untouched and unread.
- Frontmatter metadata attaches to the **first dataset** (like a blockquote,
  §5.2) and merges with one that follows: later keys win.
- A writer emits the blockquote form, never frontmatter (§9.1); frontmatter is
  an input convenience, not an output form.

---

## 10. Extensions — everything is a plugin

The core language (§1–§9) is deliberately small: typed tables, sentinels,
metadata, relationships, comments, plus three extension **primitives** —
annotations (§10.1), the fenced block/embed form (§10.3, §10.5) and templates
(§10.6). **Everything else is a plugin.** Vocabulary, formats, components and
converters are *declared*, not hardcoded, and the built-ins register through
exactly the same registry as third-party code (entry-point group
`bdutils_mdtyparse.plugins`).

A plugin contributes any combination of four kinds of declaration:

| Declaration | It adds | Spec |
|---|---|---|
| `concepts` | vocabulary annotations are written in (`ui.check`, `css.color`) | §10.1 |
| `syntaxes` | a format: id, MIME type, extensions, DSL (`md`, `html`, `csv`, `pdf`) | §10.2 |
| `blocks` | a component writers embed and bind to data (`timeline`, `pricing-table`) | §10.3 |
| `converters` | a named output target | §10.4 |

The extension surface is **additive and forward-compatible**: a v1.0 document
using a concept, block or syntax this parser has never heard of still parses;
validation warns; renderers ignore what they cannot render.

### 10.1 Concepts and annotations

A **concept** is an indexed term in the taxonomy: a lowercase dotted id
(`core.scalar.int`, `ui.check`), a domain, a summary, a lifecycle status, and
— for concepts meant to be attached — a declared list of parameters.

An **annotation** attaches a concept to a dataset or a column. It is
presentation metadata: it never changes a cell's value or a column's type.

```
annotation  := '@' concept-id ( '(' args? ')' )?
args        := arg ( ',' arg )*
arg         := key ( '=' value )?        # a bare key is a flag
value       := bare-token | '"' quoted '"'
```

- On a **dataset** — a metadata line (§5):

  ```tmd
  > @ui.table(group=year, rollup=union)
  > @ui.badge
  ```

- On a **column** — part of the type expression, composing with the other
  modifiers (§3.2):

  ```tmd
  | arch: enum(x86\|arm) @css.color(value=x86, color=#d9480f) @ui.legend |
  ```

Bare values may not contain whitespace, `,`, `(` or `)` — quote anything else
(`label="Arm \u2014 2024"`). Unknown concepts, unknown arguments, bad enum
values, missing required arguments and column arguments that name no column
are **warnings**, never errors: annotations are guidance, the data still
validates. The same tolerance covers *misuse*: the column a concept or its
argument names must have the shape its view reads — a chart series is
numeric, a timeline lane is a bool check column, `media` is an
`embed(<syntax>)`, a glyph column holds text, and `@ui.check` itself marks a
bool column — and a `value=` argument must occur in the column's data (or in
its declared `enum()`): a value no row carries labels nothing. Both are
warnings with their own codes (`mdty.binding.column_type`,
`mdty.annotation.value_unused`, §14.4).

### 10.2 Syntaxes

A **syntax** is a declared language/format: an id (`md`), a MIME type
(`text/markdown`), file extensions (`.md`, `.markdown`), a kind (`markup`,
`text`, `code`, `structured`, `document`, `image`, `binary`) and a one-line DSL
note. Declaring a syntax
is what makes a target *addressable* — by id, extension or MIME:

```bash
mdty convert report.mdty --to html          # id
mdty convert report.mdty --to .html         # extension
mdty convert report.mdty --to text/html     # MIME
```

A syntax may be declared **without** a local converter (`txt`, `pdf`, `docx`,
`xlsx` ship declared in the `mdty.docs` plugin): the vocabulary is complete,
and whichever plugin brings a converter makes one usable. Converting to a
declared-but-unconvertible syntax fails with exactly that explanation rather
than "unknown target".

**Invariant.** A converter may only write a syntax that is declared
somewhere in the registry. New output formats are added by declaring the
syntax and registering the converter together — never by inventing a target
string.

### 10.3 Blocks

A **block** is a component instance: a standard Markdown fenced code block
whose *info string* is the block-type id, attached to the dataset it follows
(or precedes).

````tmd
# Milestones

| year: int | arch: enum(x86\|arm) | simd: bool @ui.check |
|-----------|----------------------|----------------------|
| 2013      | x86                  | true                 |

```timeline
x: year
marker: arch
```
````

- **One property grammar.** A block body is a property list: one
  `key: value` per non-blank line — the same shape as metadata (§5), so the
  whole language keeps a single property syntax. Malformed lines and duplicate
  keys are parse errors; blocks are attached to the dataset in force.
- **The DSL belongs to the plugin.** Which keys exist, which are required,
  which values they accept and what they mean is the block type's
  declaration. The built-in `timeline` accepts `x` (required), `marker` and
  `lanes` — every one of them names a column of the dataset, which is how a
  generic component is *bound to data*.
- **Rendering composes.** A converter does not need to know what a block is:
  it asks the registry to render each block for its target
  (`options.render_block`). A `timeline` declared by the web plugin therefore
  renders inside any converter that composes blocks — including a
  third-party one — and a block whose type or target nobody handles is simply
  skipped.
- **Unknown blocks are warnings.** A document written against a newer
  protocol version still parses and validates; only the unknown block is
  reported and ignored.

### 10.4 Plugins, the registry, and what "everything is a plugin" means

The registry owns four indexes built from plugin declarations:

| Index | Keyed by | Used for |
|---|---|---|
| concepts | dotted id | validating annotations |
| syntaxes | id, extension, MIME | resolving `--to` targets |
| blocks | block id | parsing and rendering blocks |
| converters | target id | `mdty convert` |

Registration is strict wherever a mistake would be silent: plugin ids,
concept ids, syntax ids, block ids, theme ids, layout ids and converter targets
are unique, and an extension is claimed by exactly one syntax. Cross-plugin links (a block
rendering into a target, a converter writing a syntax) are checked as
registry invariants so registration order never matters.

```bash
mdty plugins  list|info     # what is installed, and what each plugin contributes
mdty concepts tree|search|show
mdty syntaxes list|show     # id, MIME, kind, extensions, converter?, provider
mdty blocks   list|show     # property DSL (* = required) and render targets
mdty version                # implementation, protocol and document versions
```

**Protocol support.** Every plugin — concept pack, syntax, block, converter
or connector — declares the protocol range it works with: a minimum,
optionally pinned:

```python
PluginInfo("acme.bridge", "Acme bridge", support=Support("1.1", pinned="1.1.0"))
```

`Support("1.0")` renders `>=1.0` and means "this protocol revision and
newer"; a pin renders `==1.0.0` and is for plugins that implement one exact
revision of the vocabulary (the bundled `mdty.web` pack pins, because its
HTML/CSS output is written against this revision). Versions are dotted
numbers compared component-wise, with missing components read as zero —
`1.0` and `1.0.0` are the same protocol version, exactly as they are aliases
in the file format (§5.1).

The registry refuses a plugin whose range does not cover this build's
protocol version (`bdutils_mdtyparse.protocol.PROTOCOL_VERSION`), and skips
an out-of-range third-party entry point with a logged reason instead of
taking the CLI down. `mdty version` prints each plugin's declared range.

The core itself is not special: `mdty.core` registers the `core.*` concepts,
the `mdty` syntax and the canonical writer, and *nothing else*.  The reference
implementation's other packs are plugins too — `mdty.data` (json/csv),
`mdty.markdown` (md), `mdty.theme`, `mdty.web` (html + component blocks),
`mdty.charts`, `mdty.reveal`, `mdty.docs`, and docsparse's `mdty.docsparse` plugin (published by that
package through the entry-point group) — each registered
through the same API a third party would use, and none of them importable by
the core.

### 10.5 Embeds — typed content, inline or fenced

Content that belongs to *another* syntax travels inside the document as an
**embed**: typed by a declared syntax (§10.2), delivered inline or fenced,
and written down as raw text, as bytes, or as compressed bytes.

**Inline** — a column type, one payload per cell:

```tmd
| id: int | icon: embed(svg, encoding=base64) |
|---------|---------------------------------------|
| 1       | PHN2ZyB4bWxucz0i…                     |
```

**Fenced** — a whole payload between fences:

````tmd
```embed(mermaid, encoding=base64, compression=gzip)
H4sIAAAA…
```
````

The three knobs:

| Argument | Values | Meaning |
|---|---|---|
| *(positional)* | a declared syntax id | Types the payload: its MIME type, and how renderers treat it |
| `encoding` | `text` (default) · `base64` · `hex` | `text` is UTF-8 as written; the others decode to bytes |
| `compression` | `none` (default) · `gzip` · `zlib` · `zstd` | Applied *under* the encoding — decode first, then decompress |

Rules that keep payloads unambiguous:

- **Decoding order is fixed**: decode, then decompress. Compression with
  `encoding=text` is a parse error — compressed bytes are not text; use
  `base64` or `hex`.
- **A fenced body is raw.** Comments, `key: value` lines and blank lines
  inside an embed are payload; nothing in it is interpreted.
- **The type is the syntax.** `embed(png)` resolves `image/png`; a renderer
  that knows the syntax inlines it (SVG), draws it (images as data URIs),
  fences it (mermaid), or describes it (arbitrary bytes).
- **Unknown syntax and undecodable payload are warnings** — forward-compatible
  like every other extension surface; the document still parses and converts.

The built-in `html` target renders:

| Payload | Output |
|---|---|
| `image/*` (png, …) | `<img src="data:image/png;base64,…">` — the bytes stay inside the page |
| `svg`, `html` | emitted inline (the document is trusted input, like the rest of the file) |
| `mermaid` | `<pre class="mermaid">` — a page that loads Mermaid upgrades it |
| `bin` / other binary kinds | a note with the decoded size |
| everything else | a `<pre><code class="language-…">` block |

The `md` target emits a fenced block of the payload's own syntax — docsparse
renders `mermaid` diagrams itself — and a data-URI image for image syntaxes.

### 10.6 Templates — extends and merge strategies

A **template** is a named set of column definitions that datasets and other
templates extend. It is declared with a fenced ``template(...)`` block, whose
body is the same grammar as a table header — one column per line — plus
dataset-level annotations and comments:

````tmd
```template(milestone)
title: str "Change"
detail: str "Detail"
year: int [2010..2024] "Year"
source: str? -> Sources.id          # a relationship, inherited like any modifier
@ui.table(group=year, rollup=union)
```
````

```
template-decl := fence 'template' '(' name (',' arg)* ')' newline template-line* fence
template-line := coldef | annotation | comment
coldef        := name ':' type | name      # bare: inherit from `extends=`
```

A dataset extends a template with the ``template`` metadata key, and may then
write **bare column names** — the template already says what they are:

```tmd
> template: milestone

# Milestones

| year | title | detail | simd: bool "SIMD" @ui.check |
|------|-------|--------|--------------------------|
| 2013 | …     | …      | true                     |
```

A bare name inherits the whole definition: type, modifiers, annotations and
relationships. A **redeclared** name (`year: str`) merges under the
template's **merge strategy**:

| `merge=` | Meaning |
|---|---|
| `override` *(default)* | the declaration replaces the inherited definition |
| `merge` | field-level: the declaration wins where it specifies something, the template fills every gap (range, description, default, …) |
| `keep` | the inherited definition wins; the declaration is dropped with a **warning** |
| `error` | the redeclaration is reported as an **error** (the declaration still wins, so resolution is deterministic) |

```tmd
```template(reading, extends=milestone, merge=merge)
value: float [0..1]      # redeclared — merged, not replaced
unit: enum(c|f) = c      # added
```
```

Rules that keep this predictable:

- **One namespace per name.** Merging is by column name, and the template's
  strategy decides what a redeclaration means. Annotations have no conflict
  to resolve: they concatenate (declaration first, then inherited, exact
  duplicates dropped).
- **Templates are document-scoped and declared before use.** A template may
  stand anywhere in the file, but it must precede every dataset (or template)
  that extends it — parsing stays single-pass and errors stay local.
- **`extends` carries the shape.** A child template's effective columns are
  the parent's, in order, followed by its own additions; a dataset's columns
  are its own (its rows stay positional against its own header).
- **Relationships ride along.** A `-> Table.column` modifier inherited from a
  template is validated against the resolved document like any other foreign
  key.
- **Merge outcomes are validation findings**, not exceptions: `keep` drops are
  warnings, `error` redeclarations are errors, and both describe the column
  and the template they came from.

```bash
mdty templates list <file.mdty>          # declared templates, policy, who extends them
mdty templates show <file.mdty> <name>   # effective columns, annotations, strategy
```

### 10.7 Presentation resources — themes, icons, emoji

*How a document looks* is a resource, not a hardcoded style. Three kinds are
declared by plugins and indexed by the registry:

| Resource | Declared as | Resolved by |
|---|---|---|
| **Theme** | a palette: a `light` scheme and an optional `dark` one, over the colour tokens below | `> theme: id`, `--theme`, `@css.color(token=…)` |
| **Icon** | named SVG inner markup, 24x24, drawn in `currentColor` | `@ui.icon`, `cards`/`panes` icon columns |
| **Emoji** | a shortcode → character (with aliases) | `@ui.emoji`, `panes` glyphs |

The **colour tokens** are protocol vocabulary — a renderer emits each as the
CSS custom property `--mdty-<token>` and styles everything through it, so a
theme restyles the whole document:

`bg`, `panel`, `text`, `muted`, `border`, `accent`, `accent-text`,
`positive`, `warning`, `danger`, `info`, `code`.

A theme MUST define every token in each scheme it declares (the registry
reports one that does not as an invariant violation, `PluginRegistry.problems()`)
and there MUST be a `default` theme, because a
document that names none falls back to it. The built-in `mdty.theme` pack
ships `default` and `contrast` together with an icon set and an emoji table;
any plugin may add more themes, icons or shortcodes:

```python
SimplePlugin(
    info=PluginInfo("acme.solar", "Solar", support=Support("1.0")),
    themes=(Theme(id="solar", title="Solar", light=…, dark=…),),
    icons=(Icon(name="sun", svg='<circle cx="12" cy="12" r="6"/>'),),
    emojis=(Emoji(name="sunrise", char="🌅", aliases=("dawn",)),),
)
```

Icon and emoji names resolve **first provider wins**, and `plugin-id:name`
always addresses one provider exactly (`mdty.theme:check`); a theme or layout
id must be unique — the registry refuses a second provider.

A theme a plugin does not declare can still be *referenced*:
`> theme: <scheme>:<name>[@<version>]` (for example `design:acme-solar@1.2.0`)
names a palette the **host** owns — an approved brand theme, a stored artefact —
and the host resolves it through `ConvertOptions.theme_resolver` (a callable
`ThemeRef -> Theme | None`). A reference is looked up once per render, only when
the document (or the caller) names one; the resolved theme is indexed under the
reference as written, so a renderer resolves it exactly like a provided id.
Nothing about a reference is special otherwise: a host that cannot resolve it,
or one that was given no resolver, gets the default theme and validation's
unknown-theme warning (§5.4). A glyph nobody
provides is never fatal: the renderer prints the name itself and validation
warns — the same forward-compatible stance as unknown concepts.

```tmd
> theme: contrast
> scheme: dark

# Team

| name: str | icon: str @ui.glyph | state: str @css.color(value=blocked, token=danger) |
```

```bash
mdty themes list|show      # provided palettes and their tokens, scheme by scheme
mdty icons  list [--search glyph]
mdty emojis list [--search shortcode]
```

#### Colour, and where it lands

`@css.color` has two forms, and they differ in *what carries the colour*.  Both
resolve to a theme variable — never a literal — so a cell follows the palette:

| Form | Meaning | Renders as |
|---|---|---|
| `@css.color(value=x86, token=positive)` | a per-value map — the same map markers and legends read | the **cell text**, coloured with `var(--mdty-positive)` |
| `@css.color` (no `value=`) | the cells **name their own token** | a **swatch** in that colour beside the text, which stays readable |

The second form is what a token reference needs: a column of `bg`,
`accent-text`, `danger` … shows the palette by itself, without pretending that
a colour designed for a background can be read as text.  A cell naming
something that is not a token renders plain, and validation warns.

Structure gets the same treatment: `--mdty-cols` (default `2`, set per section
by `@ui.layout(mode=grid, columns=n)`) is a protocol-owned custom property
defined in `:root` like the tokens, so no rule ever reads an undefined
variable.

#### Avatars — `@ui.avatar`

An entity's avatar is a presentation resource like an icon, resolved **per row**. `@ui.avatar` annotates the column that
names the entity (`kind`, plus the columns that carry what the row knows: `src` an image URL / `data:` URI, `hash` the
MD5 of the contact's email — never the email —, `domain`, `seed`; `providers` an ordered `+`-joined chain; `size`, `shape`).
Providers (`AvatarProvider`: pure URL builders, `network=True` when the image is remote) and entity kinds (`AvatarKind`:
the DiceBear collection and frame) are plugin-provided, indexed by the registry like icons, and a host adds its own
(a Logo.dev provider, a blob-cached store). The standard pack `mdty.avatars` ships `src`, `gravatar` (`d=404`), `favicon`,
`dicebear` (the portal's `dicebearAvatar` URL) and `initials` (a self-contained SVG `data:` URI — deterministic hue,
always resolves); the default chain is `src → gravatar → logodev → favicon → dicebear → initials`, and the renderer
**always ends a cell on the offline initials** whatever chain was written. The html target nests remote avatars as
`<object>` fallbacks so a failed image degrades with no script — except a row's own `src` photo, which can name any host and so is a CSS background layered over the chain (an `<object>` would run an SVG's script); an `untrusted` render (and `avatar_network=False`) makes
no third-party request — only `data:` images and initials. `md`, `json` and `csv` ignore the annotation (the cell stays
the label). A `cards` block renders the avatar of its title column. The columns an avatar reads (`src`, `hash`) are
usually noise in a table: `@ui.hidden` keeps such a column as data and omits it from the html grid.

### 10.8 Components — cards, panes, and htmx

Two more block types (§10.3) turn rows into layout. Both bind by **column
name**, one instance per row:

| Block | Properties | Renders as |
|---|---|---|
| `cards` | `title`*, `body`, `media`, `icon`, `href`, `heading`, `columns` | a responsive grid of cards; `media` takes an embed (image/svg), `icon` a glyph, `href` makes the card a link |
| `panes` | `title`*, `body`, `icon`, `src`, `heading` | exclusive disclosure panes (`<details name=…>`, no script); `src` makes htmx fetch that pane's body on first open |

The bound column's **shape is part of the binding**: `media` needs an
`embed(<syntax>)` column, `icon` a text column naming a provided glyph,
`fragment` (slides) and every timeline lane a `bool` column, a chart series
an `int`/`float` column. A column that cannot serve its property is a
validation warning (`mdty.binding.column_type`, §10.1), never a render-time
surprise.

The **html target is htmx-native by default**: the page loads the
htmx runtime, puts `hx-boost` on the body so navigation and form posts swap
in place, and gives every server-backed component its `hx-*` wiring
(`hx-get`, `hx-target`, `hx-trigger="toggle once"`, `hx-swap`).
`--no-htmx` removes the runtime, the boost and every `hx-*` attribute — the
same document then renders scriptless, with panes falling back to their
static body.

A standalone page is otherwise self-contained: styles, theme tokens and the
page icon are inline, and a CDN runtime is always **pinned to an exact
version and served with subresource integrity**, so the render is
reproducible and a tampered asset fails closed.  Only components that
declare server backing (`src`) depend on any script at all.

```bash
mdty convert report.mdty --to html --fragment          # content only, no page shell
mdty convert report.mdty --to html --no-htmx           # a scriptless page
```

### 10.9 Decks — the `reveal` target

`mdty.reveal` renders a document as a **slide deck** that is themed by the
same resources as the page: a dataset with a `slides` block becomes one
slide per row, and a dataset without one becomes a single overview slide
(the table, exactly as the page shows it).

| `slides` property | Meaning |
|---|---|
| `title`* | column providing the slide heading |
| `body` | column with the slide's content (rich text, line breaks for flow) |
| `notes` | column with speaker notes — rendered as `<aside class="notes">` |
| `fragment` | bool column: reveal that slide's body one step at a time |

```bash
mdty convert deck.mdty --to reveal --out deck.reveal.html
```

The `reveal` syntax is declared with the `.reveal.html` extension, so
`--to .reveal.html` and `--to application/x-mdty-reveal` resolve to the same
target. reveal.js itself loads from a CDN (the deck is a page, not an
archive), and the active theme's tokens are written into reveal's own
`--r-*` custom properties — including the `prefers-color-scheme` dark
override.

### 10.10 Layouts — how wide, and how arranged

A **layout** is a named container: a width and an arrangement, contributed
as CSS by a provider (§10.7's resource model, same declaration path).

The built-in set (`mdty.theme`):

| Layout | Container | Use it for |
|---|---|---|
| `narrow` *(default)* | `max-width:780px` | reading: prose and tables |
| `wide` | `max-width:1150px` | dashboards and long tables |
| `full` | full viewport | walls, embeds, wide screenshots |
| `grid` | a CSS grid, `--mdty-cols` wide (default 2) | blocks side by side |
| `flex` | a wrapping flex row (children `flex:1 1 280px`) | a tolerant row of blocks |

Two places select one, and the CLI overrides both:

- `> layout: wide` — the **page** layout (the whole document);
- `@ui.layout(mode=grid, columns=3)` — the **section** layout of the dataset
  that carries the annotation, with `columns=` handed to the CSS as
  `--mdty-cols`.

A layout declares CSS for its own container (`.mdty-layout-<id>`) and its
direct children, nothing else; the renderer emits exactly the layouts a
document uses, so a third-party layout arrives with no renderer change and
no cost when unused. An **unknown layout id is a warning**, never an error:
rendering falls back to the default.

```bash
mdty convert report.mdty --to html --layout wide
mdty layouts list|show
```

### 10.11 Charts — structured data → SVG

A chart is a **block type** whose properties name columns, so a chart *type*
is a plugin's business: `mdty.charts` ships `chart-bar`, `chart-line` and
`chart-donut`, and a plugin adds its own (funnel, heatmap, …) by declaring a
block and reusing the shared primitives — scales, axis frame, legend, the
"one `<title>` per datum" tooltip convention.

| Property | Meaning |
|---|---|
| `x`* | category column (the axis labels) |
| `y`* | numeric column(s) to plot — **comma-separated names give several series** |
| `title` | literal heading above the chart (not a column) |

```tmd
| quarter: str | emea: float | amer: float |
|--------------|-------------|-------------|
| Q1 2025 | 2.4 | 3.1 |

```chart-bar
x: quarter
y: emea, amer
title: Revenue (€M)
```
```

Rules that keep them honest:

- **Series colours are theme tokens** (`accent`, `info`, `positive`,
  `warning`, `danger`, `muted`), so a chart restyles with the document's
  theme — and a chart and its page never disagree on colour.
- **The chart frame is shared**: value ticks with gridlines, category labels
  (clipped with the full text in a `<title>`), a baseline, and a legend when
  there is more than one series (per-datum shares for a donut).
- **Nothing draws through CSS declarations only once**: colours travel in
  `style="fill:var(--mdty-accent)"`, never as SVG presentation attributes —
  `var()` does not resolve in an attribute.
- **A chart that cannot be drawn degrades**: the block becomes a note, the
  conversion still succeeds (§10.3).

### 10.12 Document targets from other tools — the entry-point plugin

A plugin may publish converter targets that only exist because another package is installed. The one this
build ships with is `mdty.docsparse` — `pdf`, `docx` and `xlsx`, which hand the document to docsparse:

```
document → md (the §10.2 hand-off) → docsparse's in-memory renderer → bytes
```

It is **docsparse that publishes it**, through the entry-point group `bdutils_mdtyparse.plugins` (declared in
*bdutils-docsparse*'s packaging metadata, attribute `bdutils_docsparse.mdty_plugin:PLUGIN`), and the registry
loads it exactly like any third-party plugin: mdtyparse never imports docsparse, and the targets simply do not
exist where docsparse is not installed. A plugin whose dependency is absent is the entry point's problem, not
this package's — which is why there is no bridge registry here to keep in step.

```bash
mdty convert report.mdty --to pdf  --out report.pdf
mdty convert report.mdty --to docx --out report.docx
mdty convert report.mdty --to xlsx --out report.xlsx
```

Because those targets are **binary**, the converter contract is
``str | bytes``: text targets stream to stdout, binary targets write to
`--out` (or `stdout.buffer` when piped). A converter that cannot produce
output raises a conversion error rather than writing an empty file, and
nothing is written to disk on the way: docsparse renders from the Markdown
text, so no temporary directory or path round trip exists.

### 10.13 Output contract — baseline, self-containment, demo export

**CSS/HTML baseline.** The html target pins **Baseline 2024**: every feature it
emits is *widely available* in the evergreen engines as of 2024 (Chrome/Edge
111+, Safari 16.4+, Firefox 121+) and it uses nothing newer.  That covers CSS
nesting (the layout rules rely on it), `:has()`, custom properties,
`color-scheme`, `::selection`, `<details name=…>` and
`prefers-color-scheme`.  No polyfill, no vendor prefix, no feature detection:
a page works as written.  Emitting *less* than the baseline is a conforming
subset; needing more than the baseline is not v1.0 html output.  The pin
travels in the output (`<!-- css baseline: baseline-2024 -->`), in code
(`html_render.CSS_BASELINE`) and in this section, so the three cannot drift
apart silently.

**Self-containment.** A standalone page references exactly one remote asset —
its script runtime, pinned to an exact version and served with subresource
integrity — while styles, colour tokens and the page icon are inline and every
embedded payload travels inside the document.  A **fragment**
(`--fragment`) is content only and inherits its host page's tokens: that is
the one output which is not self-contained by construction, and the reason
`--standalone` is the default.

**Demo export.** `.setup/scripts/rebuild.py` — a clizero CLI over
`bdutils_mdtyparse.tools.demo` — writes every example to every target under
`examples/_demo/`, which is generated and git-ignored:

```
examples/_demo/
  html/<category>/<name>.html    + the .mdty source beside it, README.md
  <target>/index.<ext>           the catalog for that target (see below)
  md/… mdty/… revealjs/… json/… csv/… pdf/… docx/… xlsx/…
  manifest.json                  example, target, path, bytes
  README.md                      the index of the run
```

The html tree is a **browsable mirror**: each page sits next to its source, so
the catalog's relative links resolve inside the export — over HTTP
(`.setup/serve-demo.sh`), because relative links and the htmx panes' fragment
fetches need a real origin.  **Every target directory is indexed in that
target's own type** — `html/index.html` (a page
whose cards link each child), `md/index.md` — and falls back to the plain
**Markdown baseline** (`index.md`) where the format cannot hyperlink a sibling
file: a JSON blob, a CSV, a deck built from data rows, a plugin-rendered
document.  The capability lives on the target (`Target.links`), not in the
caller.  The binary targets (`pdf`, `docx`, `xlsx`) need docsparse's plugin
(§10.12) and stay opt-in (`--bridge`).  Two properties make the export a check rather
than a souvenir: it is idempotent, and every `--to mdty` rewrite it contains
must re-validate clean — a writer whose own output warns is a bug in the
writer.

### 10.14 Document kinds — the shape a document claims

A **kind** is a declared shape: the metadata keys a document must carry, the sections it must (or may) have,
what each section holds, and the bounds on its rows.  The document says which kind it is, in its leading
metadata:

```mdty
> format: mdty
> version: 1.1
> kind: meeting-record
> kind_version: 2
```

`kind` is the id, `kind_version` the version of the declaration the author wrote against (both default to
nothing — a document that names no kind is unchecked, which is what most documents are).  A kind is *data*,
never Python: a list of section specifications, so one generic pass validates every kind, and a consumer
registers its own the way it registers everything else — `SimplePlugin(kinds=…)`, or the entry-point group
`bdutils_mdtyparse.plugins`.  This build ships exactly one: **`generic`**, which requires nothing and allows
anything, and exists so a converted artifact can say "I declare no shape of my own".

A **section spec** names the section — plain (`Meeting`) or a glob on the dotted suffix (`Content.*`) — and
says what it holds: `dataset` (a typed table, the default), `prose`, `embed`, `block` or `any`.  It may
require the section, pin the exact typed header row (`| key: str | points: int |`, compared as a string against
the document's own), bound the data rows (`rows=(1, 1)`), restrict the block types the section may contain,
and allow extra columns beyond the ones it declares.  A kind also declares the metadata keys it owns (reusing
the annotation `Param` vocabulary: name, kind, required, choices), whether sections it does not name are
allowed, and the converter targets that make sense for it (a hint for a UI, never a gate).

**Checking is one data-driven pass** (`bdutils_mdtyparse.kinds.check_kind`, reached through `validate`, which
resolves the document's own `kind:` unless the caller names one).  Its findings are labelled `mdty.kind.*`,
their group and per-level severity decided by the checks manifest like every other label:

| finding | severity | when |
| --- | --- | --- |
| `mdty.kind.missing_section` | error | a section the kind requires is absent |
| `mdty.kind.bad_shape` | error | the section holds something else (a prose section with a table, …) |
| `mdty.kind.column_mismatch` | error | the columns are not the declared ones (or lack them, with `extra_columns`) |
| `mdty.kind.row_range` | error | fewer or more data rows than the kind allows |
| `mdty.kind.unknown_block` | error | a block type the section's declaration does not allow |
| `mdty.kind.unknown_meta` | error / warning | a required metadata key is missing / an undeclared key is present |
| `mdty.kind.unknown` | warning | the id nobody registered — a typo, or a producer from the future |
| `mdty.kind.version_ahead` | warning | `kind_version` is newer than the registered declaration |
| `mdty.kind.unknown_section` | warning | a section the kind declares no space for |

The *asymmetry is deliberate*: a document that claims a shape and does not have it is lying — an error — while
a document from a newer producer (an unknown kind, an unknown section, a version from the future) must still
load and be converted, so it warns.  Nothing here rewrites a document: a kind whose `kind_version` is older
than the declaration may register an `upgrade(document, from_version)` callable, and the *reader* that decides
to migrate calls it; validation only reports.  The section `mdty.provenance` (a splice record an include
writes, §10.15) belongs to the engine and is never a kind's business.

**Reading through a kind.**  `Dataset.records(Model)` builds one model per row, each column as a keyword
argument; `Document.bind({"Meeting": Meeting, "Topics": Topic})` does that per section and refuses a document
that does not have the section its kind declares.  A column name that is not a Python identifier is mapped
through `rename={"Key points": "key_points"}`; an empty cell, `null`, `unknown` or `n/a` binds as `None`.  No
model library is imported — any callable taking keyword arguments fits, so a dataclass, a plain class and a
pydantic model are all the caller's choice.

**The surface.**  `mdty kinds list` (what is declared), `mdty kinds show <id> [file]` (one declaration in
full, plus what a document actually declares), `mdty kinds schema <id>` (the skeleton text a kind's document
starts from — its metadata block, its sections, its typed headers) and `mdty validate --kind <id>` (check a
document against a shape it does not declare itself).

### 10.15 Includes — another document's sections, fetched explicitly

A third grammar-owned fence, beside `embed(...)` (§10.5) and `template(...)` (§10.6), names *another
document* and asks for its sections:

````
```include(bundle:osslc-base@>=1,<2/units/header, only=Slots|Parts, as=Header)
note: pinned for the 2026 template refresh
```
````

`<ref>` is `<scheme>:<opaque>[@<range>]` and the body is `key: value` **binds** (free-form: `note`,
`actor`, `at`, `source` — what a host or an audit wants to say about the fetch).  `only=` names the sections
to take (a comma or pipe list; empty = every section) and `as=` names what they become: one section is
renamed outright, several are **prefixed** (`Base.Slots`, `Base.Parts`) so a kind's `Content.*` glob can
address them.  A document may switch the whole mechanism off with `> include_policy: deny` (§5.3).

Parsing and validation never fetch anything (§15): the parser records the include, and validation checks the
reference grammar, the `only=` names and the policy statically.  **Resolving is the host's seam**, and it is
explicit — `bdutils_mdtyparse.includes.expand(document, resolver, *, limits, at, actor)`:

* the host passes a `Resolver` (`resolve(ref) -> Document | None`); `None` means *not mine* and expansion
  refuses the reference by name.  The reference is never a path the parser resolves itself — what `bundle:`
  or `doc:` means to the platform is the platform's business;
* the resolved document's sections replace the fence's section **in place** (a renamed or prefixed section
  lands beside the one that carried the include), its preamble prose takes the fence's position, and its
  `template(...)` declarations join the host's (prefixed by `as` when one is given).  What the included
  document's *leading metadata* says — its `title`, `format`, `kind`, `id` — is dropped: an include brings
  content, never another document's identity;
* every spliced section is tagged with the reference it came from, so a finding about it names the include
  as its `source` rather than the file it happened to be spliced into;
* one `imported` row per include is appended to `mdty.provenance` (§5.4) — `step`, `actor`, `at`, `source`,
  `ref` and the fence's `note`.  `at` is the caller's to pass (`--at` on the CLI) so a recorded expansion is
  reproducible;
* a cycle, a depth past `ParseLimits.include_depth` (4 in the untrusted preset, 8 trusted), more includes
  than `ParseLimits.includes`, an included set past `ParseLimits.expanded_bytes`, a section name the host
  already has (unless `as` avoids it), a template that is already declared, and an `only=` that names no
  section are all `MdtyIncludeError` — an expansion either happens completely or not at all.

A stored document therefore keeps its includes; a preview, an export or a conversion that needs the real
content expands first.  `mdty expand` is that call on the CLI (`--resolve DIR` for `file:` references,
defaulting to the document's own directory), and `mdty format` re-emits a document in canonical text (§9.1) —
`--check` is the gate that says whether a file already is.

### 10.16 The preview contract — addressable nodes, one node's HTML, plain text

An editor does not re-render a page on every keystroke: it holds what it has and asks what changed.  That needs
a **node list** and a way to render **one** node, both independent of the render options (theme, scheme, layout),
and both owned by the document layer — `bdutils_mdtyparse.preview`:

* `nodes(document) -> tuple[PreviewNode, ...]` — every addressable node in document order.  A **section** node's
  `id` is the section's anchor and its `hash` is the content hash of *what the section itself owns* — its name,
  its lead-in, its table, its blocks — so editing one paragraph does not move its section;
  a **prose run** is one node per block (heading, paragraph, list, quote, fence, table, figure, rule), its `id`
  the heading's or figure's anchor when it has one and its content hash otherwise.  `line`/`end_line` are 1-based
  source spans (0 when the document was built in memory).  A block or an embed is deliberately **not** a node:
  its renderer owns its markup, so a change inside one moves its section's hash and the client patches the
  section;
* `node_html(document, node_id, options=…) -> str | None` — that node rendered on its own, byte-identical to the
  element a full render writes, so a patch can replace one element.  `None` for an address the document does not
  have;
* `text(document) -> str` — the plain text of a document: each section's name, its lead-in, its prose (one line
  per node, a heading's `{#anchor}` suffix stripped) and its table as tab-separated lines.

The rendered HTML carries the same address on every node it can be patched by: `<section … data-mdty-node="…"
data-mdty-lines="first-last">` and the prose elements' own `data-mdty-node`/`data-mdty-lines`.  A patch protocol
(what the backoffice's `POST /mdty/preview` speaks) is therefore a diff over `nodes()`: an address whose hash
changed is re-rendered with `node_html`, an address that disappeared is removed, and an address that appeared is
inserted in `nodes()` order.

---

## 11. Prompting Guidance

How to use TMD in prompts:

1. **Give the schema, ask for rows.** The header row is the contract:

   ```
   Return the result as a TMD table with exactly these columns:
   | name: str | age: int | email: str? | tags: str[] |
   |-----------|----------|-------------|-------------|
   ```

2. **Ask for `count` verification.** Include `> count: N` in the metadata and
   instruct the model to keep it accurate — this catches truncated output.

3. **Use `null` explicitly.** Tell the model: *"Use null for unknown values,
   never invent data."* TMD makes that instruction enforceable.

4. **Multi-dataset prompts.** Related tables in one document let the model
   produce consistent foreign keys (see §6).

5. **Constraints are instructions.** `int [0..150]` is a machine-checkable
   way to say "age between 0 and 150" — stronger than prose.

6. **Sentinels are instructions.** `null` = known absent, empty = not
   provided, `UNKNOWN` = exists but unknown. Tell the model which to use:
   *"Leave the cell empty if you don't know; write `null` only if the value
   is confirmed absent."*
7. **Ask for the separator row.** A parser MUST accept a table without the
   Markdown separator (§2), so its absence is not an error you can rely on —
   say it explicitly in the prompt if a downstream Markdown viewer must
   render the table. A missing separator is the one common model omission
   the protocol deliberately tolerates.

---

## 12. Comparison

| Capability | CSV | JSON | TMD |
|---|---|---|---|
| Readable in a prompt | ✅ | ❌ (noisy) | ✅ |
| Type declarations | ❌ | ✅ (schema-less) | ✅ inline |
| Explicit null | ❌ | ✅ | ✅ |
| Null vs missing (sentinels) | ❌ | ❌ | ✅ |
| Arrays / enums | ❌ | ✅ | ✅ |
| Nested objects | ❌ | ✅ | ✅ (dot-path) |
| Multi-dataset | ❌ | ✅ (array of objects) | ✅ |
| Relationships | ❌ | ❌ | ✅ (`->`) |
| Metadata | ❌ | ❌ | ✅ (blockquote) |
| Comments | ❌ | ❌ | ✅ |
| Renders in Markdown | ❌ | ❌ | ✅ |
| Parse cost | trivial | moderate | trivial |

**When to use TMD:** any time structured data crosses an LLM boundary — as
prompt input, as a requested output format, or as a data-exchange format
between tools that both speak Markdown.

**When not to use TMD:** machine-to-machine APIs with existing JSON schemas
(keep JSON); data with deep, irregular nesting (keep JSON); very wide tables
(> ~20 columns — consider splitting datasets).

---

## 13. Open Questions

Deliberately still open — each would change the language, so each needs a
revision rather than an additive plugin:

- Should a dataset be able to extend more than one template (ordered multiple
  inheritance), and if so how do their merge strategies compose?
- Should `T[]` arrays support a separator other than comma (e.g. `;`)?

Answered since v1.0.0, kept for the record:

- **Block bodies** — the `key: value` property list *is* the DSL; the raw body
  is kept for renderers that want free text (§10.3), and no nested syntax is
  promised.  A component that needs richer input takes a column (§10.11).
- **Conversion direction** — syntaxes declare identity, not direction; chaining
  is a *plugin's* business, and docsparse's document-target plugin (§10.12) is the pattern:
  it composes the ``md`` hand-off and calls the other tool, instead of the
  registry learning a conversion graph.
- **Resource discovery** — themes, icons, emoji and layouts are declared by
  providers and indexed by the registry (§10.7, §10.10) rather than named in
  the spec, so a document can use a palette this build has never seen.
- **Cross-document templates** — a document keeps its own templates, and
  `include(...)` (§10.15) is how another document's sections *and* templates
  arrive: the fence is resolved by the host, and the splice is explicit, so a
  stored document never implicitly re-reads the tree.

---

## 14. Conformance

A conformance claim names the roles it covers (§1.1). "TMD 1.0 parser" and
"TMD 1.0 writer" are two different claims; an implementation MAY hold both,
and the reference implementation holds all of them. *MUST* is a correctness
requirement; *SHOULD* is what the reference does, and a divergence must be
able to say why.

### 14.1 The error model

Three layers, three different failure behaviours. They MUST NOT be mixed: a
parser that returns a half-parsed document, or a validator that raises on
bad data, is non-conforming even when its findings are correct.

| Layer | Trigger | Required behaviour |
|---|---|---|
| **Parse error** | the input is not a TMD document: a malformed row or frame, a wrong cell count, a duplicate column name, an unclosed comment/fence/frontmatter block, unbalanced backticks, an unknown template reference, a malformed block body, an unknown scalar or a repeated modifier in a type expression, a malformed embed spec | the parser MUST fail — raise, or return an error result — and MUST NOT present a partial document as a complete one (§8.3 lists the cases) |
| **Validation finding** | the document is well-formed but something it claims is wrong, or an extension it uses is unknown | non-raising, and non-mutating: a flat list of findings with severity **error** or **warning** (§14.4) |
| **Conversion error** | no converter for a target, a declared syntax with no converter, a plugin whose tool is missing, a payload that cannot be produced | the converter MUST fail with that explanation and MUST NOT write an empty or partial file (§10.4, §10.12) |

The severity split follows one rule: **a false claim about the data, or about
the document itself, is an error; a gap in the extension surface is a
warning.** An enum value outside its set, a missing required cell, a foreign
key that resolves to nothing — errors. An unknown concept argument, block
type, syntax, glyph, token or layout — warnings, because a document written
against a newer revision must still load with an older build.

A finding SHOULD identify the dataset, column and row it concerns; the
reference reports a dataset name, an optional column name, a 0-based row
index and a message, and counts rows from 1 in the message text so a reader
can find them.

### 14.2 Parser

MUST parse the grammar of §8 — including all eight well-formedness rules of
§8.3 — with the literal rules of §4.6 and the character model of §1.2 (UTF-8,
BOM, LF/CRLF). MUST accept both `1.0` and `1.0.0` as document versions, MUST
read an empty cell as `MISSING` and never as `None`, MUST keep columns in
header order and rows positional against it, and MUST NOT repair input: a row
that is not framed, or that has the wrong number of cells, is an error rather
than a guess.

### 14.3 Types and literals

MUST implement the eleven scalars (§3.1), their literal grammars (§3.4), the
modifier grammar with left-to-right composition and no repeats (§3.2), enums,
arrays, inline and dotted nesting, foreign keys, sentinels (§4.5) and the
`embed(...)` type (§10.5). MUST accept every canonical literal form and MUST
reject a value the declared type cannot represent.

### 14.4 Validation

MUST be non-raising and non-mutating, and MUST classify findings by §14.1:
data and self-claims are errors, extension gaps are warnings. The standard
checks: sentinels against optionality and defaults, enum values, ranges,
regex constraints, `count` against the row count, foreign-key targets and
values, template merge outcomes, and the extension checks of §10 (unknown
concepts, arguments, blocks, properties, syntaxes, glyphs, tokens, layouts).

Two further families are **advisory by construction** — a *warning* in the
reference, and never an error, because none of them makes the document's
claims false:

- **What a reader is told** (§14.9): a link with no text (`mdty.link.text_missing`), a link whose text
  is the target or a generic phrase (`mdty.link.text_weak`), an image with no alt text
  (`mdty.figure.alt_missing`) or one described by its file name (`mdty.figure.alt_filename`).
- **Heading order** (`mdty.heading.order`): a heading level that skips a step, or a document that starts
  below `#` — unless its title is the `title` metadata key, in which case the outline is judged from its
  first heading on.

A third family judges **a concept against the data it binds** (§10.1), also as warnings: a column a
binding names that cannot serve its view (`mdty.binding.column_type` — a chart series that is not
numeric, a slide `fragment` or timeline lane that is not bool, a card's `media` that is no embed, an icon
column that is not text, `@ui.check` on a non-bool column), and a `value=` that occurs in no row of its
column (`mdty.annotation.value_unused`).

### 14.5 Writer

A canonical writer MUST satisfy all three guarantees of §9.2 — lossless
(comments excepted), fixed point, and byte-deterministic — and MUST emit the
form §9.1 specifies, including the bare inherited column names, the separator
row after every header, and the escaping rules. It MUST NOT output `.tmd`,
MUST preserve unknown metadata keys, and MUST NOT invent values (no current
date, no host path, no generated id).

### 14.6 Renderers

A renderer MUST escape the text it emits, MUST restrict rich-text links to
`http`, `https` and `mailto` (§3.5), MUST NOT execute an embedded payload,
MUST degrade what it cannot draw (a note, a warning, never a crash), and SHOULD
inline its styles, tokens and page icon, pin any script runtime to an exact
version with subresource integrity, define every custom property it reads,
and reach at least the Baseline 2024 feature set (§10.13). Its output SHOULD
be deterministic for the same document, registry and options.

### 14.7 Plugins and the registry

Every plugin MUST declare a protocol range (`Support(min, pinned=…)`, §10.4);
a registry MUST refuse one whose range does not cover the build, and MUST skip
a broken third-party entry point with a logged reason rather than taking the
process down. Identifier uniqueness, one-syntax-per-extension, converters
writing only declared syntaxes, block renderers targeting real converter
targets, every colour token in every declared scheme, and the presence of the
`default` theme and layout are **registry invariants** and MUST hold (§10.4,
§10.7, §10.10).

### 14.8 Versioning and change control

- The **protocol version** is this document's; the **document version** is
  what a file declares (`1.0`/`1.0.0`, §5.1); the **implementation version**
  is the software's own. They move independently and `mdty version` reports all
  three.
- A 1.x revision may only **add**: a scalar, modifier, sentinel, syntax kind
  or extension primitive is a new alternative, never a redefinition — that is
  what keeps a v1.0.0 document loading.
- A document that declares a version its reader does not implement is
  **rejected** (error, §5.2). Forward compatibility is owed to *extensions*
  a document uses, not to revisions it claims.
- Deprecation is explicit and one-directional: `.tmd` and `format: tmd` stay
  accepted, are never emitted, and require a major revision to remove.
- Changing the meaning of anything in §3–§8 requires a **major** version;
  adding a plugin-declared name never does.

### 14.9 Codes, labels and lint reports

- A **code** is the machine meaning of a finding, and it never changes once published: message wording is
  prose and may be revised, the code may not (a consumer keys on it and a stored report records it). Codes
  are `mdty.<area>.<name>` and `codes.py` is their one declaration — `Code` for what `validate` and the
  document checks report, `SecurityCode` for `lint`'s source rules, `Code.RENDER_FAILED` when the render
  itself failed — plus the open `mdty.limit.<name>` family, one member per `Limit`.

| area | what it reports |
| --- | --- |
| `annotation` `binding` `block` `cell` `color` `dataset` `embed` `facts` `fence` `figure` `fk` `glyph` `heading` `id` `include` `kind` `layout` `link` `meta` `parse` `prose` `regex` `reserved` `table` `template` `type` | the document: what cannot be read, what contradicts a declaration (a kind among them, §10.14), what a reader must decide |
| `security` | what the *source text* carries that a renderer would execute — a `<script>` construct, a `javascript:` or `data:text/html` target, an inline `on…=` handler, an `embed(html)` payload, a backtracking regex — read before any renderer sees it |
| `limit` | the pipeline, not the document: a declared limit was hit during parse (`mdty.limit.<name>`, one member per `Limit` — rows per dataset, cells per document, link length, …) |
| `render` | the pipeline, not the document: the html render raised, so nothing could be screened |

- **Group and severity are not the code's business.** A code's policy group (safety, semantics, links,
  size, …) and the severity it carries at each strictness level (`draft` | `review` | `publish` | `ci`)
  live once, in the shared checks manifest (`bdutils_checkszero`: `data/checks_manifest.toml`,
  `data/lint_levels.toml`). The same document therefore reports `info` for a draft and `error` at a publish
  gate with no rule changing. A code the manifest does not declare is a hard error when the report is
  built — `tests/test_codes.py` fails first, enumerating every code this package can emit.
- **One report shape.** `report.py` turns the findings into `CheckReport` — `kind`, `level`, `profile`,
  `check_set_version`, `engine_version` and `findings[{label, message, where, group, severity, fix,
  params}]` — the shape a client branches on and a stored artifact records. The finding's own severity (what
  the rule calls it) is not part of it: the report carries the *level's* grade, which is what a door acts on.
  `profile` is the id of the check profile a door resolved (`bdutils_checkszero.PROFILES`: the level and group
  set a kind of content must pass); `mdty lint` is an explicit `--level`/`--groups` run, so it leaves the field
  empty — no profile judged it.
- **The CLI surface** (`mdty lint`): `--level draft|review|publish|ci` (default `review`) grades the
  report; `--groups a,b` narrows it to those policy groups (an unknown name is a usage error, never a
  silent pass); `--json` prints the report with a `checked` sibling saying which passes ran
  (`source`, `rendered_html` — false under `--no-html` or without docsparse (the screen's implementation),
  so "clean" is never
  confused with "not linted"); `--compat REPORT.json` compares the run against a stored report — exit 1 on
  `drift`, 0 on `match` or `recheck` (a version moved: re-record on purpose), 2 on an unreadable file.
- The exit code is the document's own verdict (findings whose rule calls them errors) **or** the running
  level's errors, or any finding at all under `--strict`. A level can raise the bar, never lower the
  document's own verdict.

---

## 15. Security Considerations

TMD is a *content* format: a document is data its author chose to hand over.
That trust boundary is the whole story, and these are the consequences an
implementation MUST or SHOULD respect.

- **Data is never markup.** Cell text, metadata values, block bodies and
  annotations MUST be escaped by every renderer (§3.5, §14.6) — a document
  cannot inject markup into a target through *data*. The one deliberate
  exception is an **embed**: `embed(html)` and `embed(svg)` are rendered
  inline by the reference html target, which means such a document is trusted
  input by definition. An implementation that renders documents from
  untrusted sources MUST NOT inline `text/html` payloads (or MUST sandbox
  them), and MUST NOT run any payload it does not itself parse.
- **Compression is an input-derived amplifier.** `compression=gzip|zlib|zstd`
  means a small file can expand without bound (a "zip bomb"). Implementations
  SHOULD cap the decoded size (and the decode ratio) before allocating; the
  reference relies on the document being trusted, and that reliance is a bug
  in any deployment that accepts documents from strangers.
- **Regex constraints are code-shaped input.** `[regex]` comes from the
  document and is executed by the implementation. Implementations SHOULD cap
  pattern length and subject length, and SHOULD reject patterns whose
  complexity is obviously unbounded (nested quantifiers) — a document should
  never be able to hang a process through a validation check.
- **`url` values are not dereferenced.** A parser MUST NOT fetch a `url`
  cell, and `schema` is metadata: a validator MUST NOT resolve it (§5.2).
- **Link schemes are an allow-list, never a deny-list** (§3.5): a renderer
  that emits `[text](url)` MUST check the scheme against `http`, `https`,
  `mailto`, and render anything else as text.
- **Scripts are pinned.** A renderer that loads a runtime from a network MUST
  pin an exact version and provide subresource integrity so a tampered or
  compromised asset fails closed rather than executing (§10.8, §10.13).
- **Nothing is written outside the output path.** Embedded payloads are never
  extracted to disk by the reference; an implementation that does extract
  them MUST treat payload-derived names as untrusted input (no path
  separators, no traversal).
- **Size limits are the implementation's job.** The protocol sets no maximum
  document, cell, row or payload size; implementations SHOULD impose their
  own and fail with a clear message rather than exhausting memory.

---

## 16. References

| Reference | Why it is cited |
|---|---|
| RFC 2119 and RFC 8174 | the requirement keywords of §1.1 (BCP 14) |
| RFC 3629 | UTF-8, the encoding of §1.2 |
| RFC 8259 | JSON, the `json` scalar's literal grammar (§3.4) |
| RFC 3339 and ISO 8601 | `date`, `datetime` and `time` literals (§3.4) |
| RFC 9562 (obsoletes 4122) | UUID literals (§3.4) |
| RFC 5322 and RFC 6531 | `email` literals, SMTPUTF8 enabled (§3.4) |
| CommonMark | the fence, table and blockquote shapes the grammar reuses (§8) |
| Baseline 2024 (web-platform-dx) | the browser-feature floor of the html target (§10.13) |
| `bdutils_mdtyparse.protocol` | this revision's machine-readable identity and `Support` (§10.4) |

Where this document and the reference implementation disagree, this document
wins — and the implementation has a bug.
