# cascade-cleanup reference

The reference for how `llm-wiki-cleanup` finds a deleted source's footprint,
decides which pages to delete versus prune, and purges dead references from
`index.md` and the wikilink graph. `SKILL.md` states the workflow at a high
level; this file specifies the normalization function, the three matching
methods, the shared-page preservation rule, and the two cleanup modes the
`normalize_ref.py` script exposes. When a rule appears in code, it appears
here verbatim — do not restate a paraphrased value elsewhere.

## Normalization rules (verbatim)

Wikilink and source-path matching is done through `normalize_wiki_ref_key`,
defined in `llm-wiki-cleanup/scripts/normalize_ref.py` (porting the
canonical function from `llm-wiki-core`'s `references/conventions.md`). The
function is the single source of truth for case- and separator-insensitive
resolution. Apply these steps in order to a raw link target or source string
`s`:

1. **Trim** — `s.strip()`. Strip leading and trailing whitespace.
2. **Backslash to slash** — `.replace("\\", "/")`. Windows-style paths become
   POSIX paths so `raw\sources\foo.md` and `raw/sources/foo.md` match.
3. **Take the leaf** — `.split("/")[-1]`. Only the final path segment matters;
   `concepts/kv-cache` reduces to `kv-cache`.
4. **Strip trailing `.md` (case-insensitive)** — when
   `leaf.lower().endswith(".md")`, set `leaf = leaf[:-3]`. So `KV-Cache.md`
   becomes `KV-Cache`.
5. **Lowercase** — `.lower()`.
6. **Remove all whitespace, hyphens, and underscores** —
   `re.sub(r"[\s\-_]+", "", leaf.lower())`. Spaces, tabs, newlines, hyphens,
   and underscores are erased.

**Punctuation other than whitespace, hyphen, and underscore is preserved.**
Commas, periods, colons, semicolons, parentheses, `#`, and CJK characters
pass through untouched (after lowercasing, which is a no-op for non-Latin
scripts).

### Reference implementation

```python
import re

def normalize_wiki_ref_key(s):
    n = s.strip().replace("\\", "/")
    leaf = n.split("/")[-1]
    if leaf.lower().endswith(".md"):
        leaf = leaf[:-3]
    return re.sub(r"[\s\-_]+", "", leaf.lower())
```

### Worked examples

| Input | Step-by-step | Key |
|-------|--------------|-----|
| `KV Cache` | trim → no `\` → leaf `KV Cache` → not `.md` → lowercase `kv cache` → erase `[\s\-_]+` | `kvcache` |
| `kv-cache` | leaf `kv-cache` → lowercase → erase hyphen | `kvcache` |
| `kv_cache` | leaf `kv_cache` → lowercase → erase underscore | `kvcache` |
| `concepts/kv-cache.md` | leaf `kv-cache.md` → strip `.md` → `kv-cache` → lowercase → erase hyphen | `kvcache` |
| `Hello, World` | leaf `Hello, World` → lowercase `hello, world` → erase spaces (comma kept) | `hello,world` |
| `react.js` | leaf `react.js` → lowercase `react.js` → no whitespace/hyphen/underscore to erase (period kept) | `react.js` |
| `ai` | leaf `ai` → lowercase → nothing to erase | `ai` |
| `OpenAI` | leaf `OpenAI` → lowercase `openai` → nothing to erase | `openai` |
| `AI Safety` | leaf `AI Safety` → lowercase `ai safety` → erase space | `aisafety` |

The last three rows are the load-bearing example. Deleting the source `ai`
yields the deleted key `ai`. `[[OpenAI]]` normalizes to `openai` and
`[[AI Safety]]` normalizes to `aisafety` — neither equals `ai`, so neither is
purged. A substring matcher would have wiped both; the normalizer does not,
because it compares whole keys, not substrings.

## The three matching methods

When a source is deleted from `raw/sources/`, build the candidate footprint by
running all three methods and unioning the results. Each method catches a
different kind of reference; relying on only one strands derived pages or
risks deleting a shared page that should have been pruned instead.

### Method A — frontmatter `sources[]` containing the filename

Grep every wiki page's `sources` frontmatter field for the deleted source.
The `sources` list holds the raw path or slug of every source backing the
page; a page that cites this source appears here. Match flexibly across the
forms a page might use:

- The full raw path: `raw/sources/foo.md`
- The leaf filename: `foo.md`
- The leaf without extension: `foo`

All three reduce to the same normalized key (`foo`) when passed through
`normalize_wiki_ref_key` after stripping the `raw/sources/` prefix and `.md`
suffix. A frontmatter-scoped `Grep` over the `sources:` field across `wiki/`
catches every citation without reading page bodies.

**Example.** Source `raw/sources/vaswani-2017-attention.md` is deleted.
`wiki/concepts/attention.md` has frontmatter
`sources: [raw/sources/vaswani-2017-attention.md, raw/sources/foo.md]`. Method
A finds `attention.md` because its `sources[]` contains the deleted path. The
page is a candidate — step 3 then decides whether to delete or prune.

### Method B — source-summary page name

Every ingest creates exactly one source-summary page at
`wiki/sources/<author-year-slug>.md` with `type: source` and `sources[]`
pointing at the deleted raw path (per `llm-wiki-ingest`'s two-step reference).
This page is the source's distillation anchor and is always a deletion
candidate — it exists only to summarize this one source.

Locate it by deriving the expected slug from the deleted source's filename
and looking for a matching page under `wiki/sources/`. The slug follows
`llm-wiki-core`'s naming rules: `author-year-slug` for authorial sources, or
one of the fallback slugs (`<author>-nd-<slug>`, `<source-year>-<slug>`, or a
stable descriptive slug) when author or year is unknown. When the slug is
ambiguous (multiple source pages could match), disambiguate by also checking
the page's `sources[]` — the source-summary page's `sources[]` is exactly the
deleted raw path.

**Example.** Source `raw/sources/karpathy-2024-llm-wiki.md` is deleted.
Method B looks for `wiki/sources/karpathy-2024-llm-wiki.md` and finds it. That
page's `sources[]` is `[raw/sources/karpathy-2024-llm-wiki.md]` — exactly the
deleted path — so the page is solely-derived and is deleted in step 3.

### Method C — frontmatter section refs

Grep every page's `related:` frontmatter field for wikilinks whose normalized
target matches the source-summary page. This catches pages that link to the
source-summary for navigation or context without citing it in `sources[]` —
for example, an entity page that points readers to the source-summary for the
full argument.

Section-anchored forms count. A wikilink like
`[[karpathy-2024-llm-wiki#the-three-layers]]` resolves to the source-summary
page (the `#the-three-layers` portion is a section anchor within that page).
Match the page portion before `#`: take the target, split on `#`, keep the
first segment, and normalize that. (Note: `#` is preserved punctuation under
the normalization rules, so `normalize_wiki_ref_key` on the full
`page#section` string would yield `pagekey#section` — strip the `#` and
everything after it before normalizing when applying this method.)

**Example.** Source `raw/sources/karpathy-2024-llm-wiki.md` is deleted;
Method B identifies `karpathy-2024-llm-wiki` as the source-summary page slug.
`wiki/concepts/llm-wiki.md` has frontmatter
`related: [[karpathy-2024-llm-wiki#the-three-layers], [memex]]`. Method C
finds `llm-wiki.md` because its `related[]` contains a section ref whose page
portion matches the source-summary slug. The page is a candidate.

### Union

Union the three result sets. Every page in the union goes to step 3 for a
delete-or-prune decision. A page may appear in multiple methods (e.g. a
concept page that cites the source in `sources[]` AND links the
source-summary in `related:`); de-duplicate by normalized slug so each page is
decided exactly once.

## Shared-page preservation rule

For each candidate page, decide based on the union of `sources[]` after this
source is removed:

1. Read the page's `sources[]` frontmatter (a section-anchored `Read` of the
   frontmatter block is enough — do not read whole bodies).
2. Remove every entry that normalizes to the deleted source's key (there
   should be exactly one; de-duplicate defensively).
3. **Keep the page if and only if at least one source remains.** Bump
   `updated` to today's ISO date; leave `created` untouched.
4. **Delete the page if zero sources remain**, or if the page is the
   source-summary page itself (whose `sources[]` is exactly the deleted raw
   path). Add its slug and title to the deleted-keys set that feeds the index
   and wikilink purges.

The rule is a union, not a vote: take the union of `sources[]`, remove this
source, and keep iff `len(remaining) > 0`. A page with no `sources[]` at all
is unsourced opinion per `llm-wiki-core` — flag it for `llm-wiki-lint` rather
than deleting it as part of this cascade.

### Worked example

Source `raw/sources/vaswani-2017-attention.md` is deleted. Three candidate
pages are found:

| Page | `sources[]` before | Action |
|------|--------------------|--------|
| `wiki/sources/vaswani-2017-attention.md` | `[raw/sources/vaswani-2017-attention.md]` | Delete (source-summary; solely-derived). |
| `wiki/concepts/attention.md` | `[raw/sources/vaswani-2017-attention.md, raw/sources/foo.md]` | Prune: remove the deleted entry, keep page (one source remains). |
| `wiki/entities/transformer.md` | `[raw/sources/vaswani-2017-attention.md]` | Delete (solely-derived; zero sources remain). |

The deleted-keys set after this step is
`{normalize_wiki_ref_key("vaswani-2017-attention"), normalize_wiki_ref_key("transformer")}`
— plus the title forms if titles differ from slugs. `attention` is not in the
set; its index line and inbound wikilinks survive.

## Index vs wikilink cleanup modes

The `normalize_ref.py` script exposes two modes via `--mode`. Both take the
same `--text-file` and `--deleted-keys` arguments; they differ in what they
rewrite and what regex anchors the match.

### `--mode index`

Rewrites `wiki/index.md`. Drops every list item whose leading wikilink
normalizes to a deleted key. The match is anchored by `INDEX_ENTRY_RE`:

```python
INDEX_ENTRY_RE = re.compile(r"^\s*[-*]\s*\[\[([^\]|]+?)(?:\|[^\]]+)?\]\]")
```

A line matches only when it starts with optional whitespace, a list bullet
(`-` or `*`), more optional whitespace, and then a `[[wikilink]]`. The
wikilink's target (group 1) is normalized and checked against the
deleted-keys set. When it matches, the entire line is dropped. Lines that do
not match the regex — prose lines, headings, lines whose wikilink target is
not in the deleted set — are passed through untouched.

Run this mode once on `wiki/index.md` after step 3 has settled the
deleted-keys set. The structural anchor is what prevents the substring
false-positive: a line like `- [[OpenAI]] — AI lab founded 2015` is not
dropped when `ai` is a deleted key, because `INDEX_ENTRY_RE` matches the line
and `normalize_wiki_ref_key("OpenAI")` is `openai`, not `ai`.

### `--mode wikilinks`

Rewrites any page that contains a dead `[[wikilink]]`. Converts each dead
wikilink to plain display text. The match is anchored by `WIKILINK_RE`:

```python
WIKILINK_RE = re.compile(r"\[\[([^\]|]+?)(?:\|([^\]]+))?\]\]")
```

For each `[[target]]` or `[[target|display]]`, the target (group 1) is
normalized and checked against the deleted-keys set. When it matches, the
wikilink is replaced with its display text — group 2 (the alias) when
present, otherwise group 1 (the bare target). When the target is not in the
deleted set, the wikilink is left intact.

Run this mode once per affected page (every page grep finds containing a `[[`
to a deleted target). Do not run it on `index.md` — step 4's `--mode index`
already handled that file. The replacement preserves the display text so the
surrounding prose still reads naturally; a sentence like
`see [[transformer|the Transformer page]] for details` becomes
`see the Transformer page for details` after `transformer` is deleted.

### Section-anchored wikilinks

A section-anchored wikilink like `[[kv-cache#how-it-works]]` has target
`kv-cache#how-it-works`. Under the normalization rules, `#` is preserved
punctuation, so `normalize_wiki_ref_key("kv-cache#how-it-works")` yields
`kvcache#howitworks` — not `kvcache`. This means the `--mode wikilinks` pass
will not automatically strip a section-anchored reference to a deleted page
when the deleted-keys set contains only the page's bare key.

Handle these explicitly: when building the deleted-keys set, also add the
section-anchored forms. For each deleted page, grep affected pages for
`[[<slug>#` and add the normalized form of each `<slug>#<section>` to the
deleted-keys set before running the `--mode wikilinks` pass. The display text
returned for a section-anchored dead link is the alias when present,
otherwise the full `slug#section` target — edit those manually if a cleaner
display is wanted.

## `normalize_ref.py` CLI

```bash
python llm-wiki-cleanup/scripts/normalize_ref.py \
  --text-file <path> \
  --deleted-keys <k1,k2,...> \
  --mode {index,wikilinks}
```

- `--text-file` (required) — path to the markdown file to rewrite
  (`wiki/index.md` for `--mode index`, or any page for `--mode wikilinks`).
- `--deleted-keys` (required) — a comma-separated list of normalized keys.
  Build it from every deleted page's slug and title via
  `build_deleted_keys([{"slug": "...", "title": "..."}, ...])`, which emits
  the normalized form of both fields so a page cited by either is caught.
  Pass an empty string to short-circuit (the script returns the input text
  unchanged).
- `--mode` (required, choices `index` or `wikilinks`) — selects the rewrite
  behavior described above.
- Output (stdout): a JSON object `{"text": "<rewritten file contents>"}`.
  Parse the JSON, take `text`, and write it back to the file. The script does
  not write files itself; the caller owns the write so a dry-run preview is
  trivial (inspect `text` before committing it).

### Building `--deleted-keys` from page infos

```python
from normalize_ref import build_deleted_keys

infos = [
    {"slug": "vaswani-2017-attention", "title": "Attention Is All You Need"},
    {"slug": "transformer", "title": "Transformer"},
]
keys = build_deleted_keys(infos)
# -> ["attentionisallyouneed", "transformer", "vaswani2017attention"]
```

`build_deleted_keys` emits the normalized form of every slug and every title
in the input list, de-duplicated and sorted. Pass the result joined by `,` as
`--deleted-keys`. Including both forms matters when a page is cited by its
title (e.g. `[[Attention Is All You Need]]`) rather than its slug
(`[[vaswani-2017-attention]]`); both must resolve to a deleted key for the
purge to catch them.

## Notes on the source

`normalize_ref.py` ports `src/lib/wiki-cleanup.ts`. The Python script is
authoritative for CLI behavior; the upstream TS source is authoritative for the
cleanup runner. Both agree on the normalization algorithm, the two
regexes (`INDEX_ENTRY_RE`, `WIKILINK_RE`), and the index-vs-wikilinks mode
split. The `build_deleted_keys` helper exists only in the Python port — the
upstream TS source builds the key set inline — so callers of the CLI must build the
infos list themselves and pass the resulting keys as `--deleted-keys`.
