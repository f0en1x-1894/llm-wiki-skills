---
name: llm-wiki-cleanup
description: This skill cascade-deletes a source from raw/sources/ together with the wiki footprint it produced, while preserving shared entities and concepts that other sources still back. Use it when the user says "delete this source and clean up", "remove X from my wiki", or when a sync detects that a source was deleted. It locates every page citing the source via three matching methods (frontmatter sources[], the source-summary page name, and frontmatter section refs), deletes the source-summary page and any solely-derived pages, prunes the deleted source from shared pages' sources[], purges dead index.md entries and dead [[wikilinks]] through normalize_ref.py anchored to wikilink structure rather than substring matching (so deleting "ai" does not wipe [[OpenAI]] or [[AI Safety]]), removes the ingest-cache entry, and appends a log.md entry.
---

# llm-wiki-cleanup

The cascade-deletion skill for the `llm-wiki-*` family. Remove a source from
`raw/sources/` and every wiki artifact that exists only because of it, while
leaving shared entities, concepts, and synthesis pages intact for the sources
that still back them. Cleanup is the inverse of ingest: it shrinks the wiki
deliberately, never silently, and it never edits `raw/` except for the one
deletion the user requested.

Resolve project context via `llm-wiki-core` before starting: walk up to the
project root (the directory holding both `purpose.md` and `schema.md`), locate
runtime state at `<root>/.llm-wiki/`, and read `purpose.md` so the cleanup
frames each re-evaluation against the project's actual scope. A page that looks
solely-derived may in fact be a key concept the project cannot afford to lose;
if a shared page would drop to zero remaining sources after pruning, surface
that to the user rather than deleting silently. Read `wiki/index.md` and tail
`wiki/log.md` to see the current catalog and recent operations before
mutating anything.

## The cascade, in order

Run these steps in order. Each later step depends on the deleted-keys set built
by the earlier ones. Never skip straight to the index/wikilink purge — the
deleted pages must be known first, or the script cannot tell which entries to
drop.

### 1. Delete the source from `raw/sources/`

Delete `raw/sources/<source-filename>` (the one file the user named). This is
the only `raw/` mutation cleanup ever performs. Record the raw path and the
source's slug form (the leaf of the path minus extension); both feed the
matching step below. Do not touch any other `raw/` file — assets, sibling
sources, and the `raw/assets/` tree are out of scope unless the user explicitly
names them.

### 2. Find related pages by three matching methods

Build the candidate footprint by running all three methods and unioning the
results. Each method catches a different kind of reference; relying on only one
strands derived pages or, worse, deletes a shared page that should have been
pruned instead. The exact rules, regexes, and worked examples are in
`references/cascade-cleanup.md`; the summary:

- **Method A — frontmatter `sources[]` containing the filename.** Grep every
  wiki page's `sources` frontmatter field for the deleted source's raw path or
  its leaf filename. This is the primary provenance chain: every page that
  cites this source as backing appears here. Match the path flexibly — a page
  may cite `raw/sources/foo.md`, `foo.md`, or `foo`, and all must resolve to
  the same deleted source.
- **Method B — source-summary page name.** Look for the page in
  `wiki/sources/` whose slug derives from the deleted source's filename (per
  the `author-year-slug` rule, with the fallback slugs documented in
  `llm-wiki-ingest`'s two-step reference). This page exists for every ingest
  with no exception and is the source's distillation anchor — it is always a
  deletion candidate.
- **Method C — frontmatter section refs.** Grep every page's `related:`
  frontmatter field for wikilinks whose normalized target matches the
  source-summary page, including section-anchored forms
  `[[source-summary#section]]` (match the page portion before `#`). This
  catches pages that link to the source-summary for navigation without citing
  it in `sources[]`.

Union the three result sets. Every page in the union is a candidate for
deletion or pruning; the next step decides which.

### 3. Per page: delete, or prune the source from `sources[]`

For each candidate page, decide based on how many sources back it after this
one is removed. Read the page's `sources[]` frontmatter (a section-anchored
`Read` of the frontmatter block is enough — do not read whole bodies):

- **Shared entity, concept, synthesis, or comparison page (multiple sources).**
  When the page's `sources[]` lists more than one entry, remove only this
  source from `sources[]` (de-duplicated by normalized path), bump `updated`
  to today's ISO date, and **keep the page**. The page is still backed by its
  other sources; deleting it would orphan knowledge those sources still
  support. Leave `created` untouched. If the page's body has a section that
  exists solely to summarize this deleted source, leave the section in place —
  content removal is an editorial decision for `llm-wiki-lint` or a manual
  edit, not a side effect of source deletion. Record the prune so the log
  entry can name the page.
- **Source-summary page (Method B), or any page solely-derived from this
  source.** When the page's `sources[]` lists only this source (or the page is
  the source-summary itself, whose `sources[]` is exactly the deleted raw
  path), delete the page. Add its slug and title to the deleted-keys set that
  feeds steps 4 and 5. If the page has no `sources[]` at all, treat it as
  unsourced opinion per `llm-wiki-core` and flag it rather than deleting — it
  may be a stale page a lint pass should handle.

The shared-page preservation rule is a union, not a vote: take the union of
`sources[]` across the page, remove this source, and keep the page if and only
if at least one source remains. The exact rule with a worked example is in
`references/cascade-cleanup.md`.

### 4. Purge deleted pages from `index.md`

For every page deleted in step 3, drop its line from `wiki/index.md`. Use the
normalization script so the match anchors on wikilink structure, not on a
substring of the line:

```
python llm-wiki-cleanup/scripts/normalize_ref.py \
  --text-file wiki/index.md \
  --deleted-keys <k1,k2,...> \
  --mode index
```

`--deleted-keys` is a comma-separated list of normalized keys for every
deleted page. Build it by passing each deleted page's slug and title through
`normalize_wiki_ref_key` (the script's own `build_deleted_keys` helper does
this from a list of `{slug, title}` infos — emit both forms so a page cited by
either its slug or its title is caught). The script reads `index.md`, drops
every list item whose leading `[[wikilink]]` normalizes to a deleted key, and
prints a JSON object `{"text": ...}` with the rewritten file. Write that text
back to `wiki/index.md`.

The match is structural: the script's `INDEX_ENTRY_RE` requires the line to
start with a list bullet followed by a `[[wikilink]]`, and it normalizes only
the wikilink target. A line whose body happens to mention the deleted page's
name in prose is not touched. This is what prevents the substring
false-positive described under "Why Normalization Matters" below.

### 5. Remove dead `[[wikilinks]]` from every remaining page

Every page that linked to a deleted page now has a dead wikilink. Convert each
dead `[[target]]` to plain display text (the target itself when no alias was
given, or the alias when `[[target|alias]]` was used). Run the same script in
`wikilinks` mode, once per affected file:

```
python llm-wiki-cleanup/scripts/normalize_ref.py \
  --text-file <page.md> \
  --deleted-keys <k1,k2,...> \
  --mode wikilinks
```

The `--deleted-keys` set is the same as step 4. The script's `WIKILINK_RE`
matches `[[target]]` and `[[target|display]]`, normalizes the target, and
replaces a dead match with its display text (or the bare target when no
display alias was provided). Run it on every page that grep finds containing a
`[[` to a deleted page — do not run it blindly across the whole tree, and do
not run it on `index.md` (step 4 already handled that file in its own
list-item mode).

### 6. Remove the source from the ingest cache

Drop the deleted source's entry from the SHA256 ingest cache so a later sync
or retry does not treat it as already-ingested:

```
python llm-wiki-ingest/scripts/ingest_cache.py remove \
  --project <root> \
  --source <source-path-or-filename-as-keyed-in-cache>
```

The `--source` argument must match the key the cache uses (the same identifier
`ingest_cache.py save` recorded when the source was first ingested — typically
the raw path or filename). After `remove`, the cache entry is gone; a
re-ingest of a source with the same filename (if it ever returns) starts
fresh rather than being skipped as a stale hit.

### 7. Append a cleanup entry to `log.md`

Append a dated entry to `wiki/log.md` recording what was removed. The format
follows `llm-wiki-core`'s log convention:

```
## [YYYY-MM-DD] cleanup | <source filename or title>

- Deleted source raw/sources/<filename>
- Deleted N solely-derived pages: [[slug-a]], [[slug-b]]
- Pruned source from M shared pages: [[slug-c]], [[slug-d]]
- Purged dead index.md entries and [[wikilinks]] via normalize_ref.py
- Removed ingest-cache entry
```

Never rewrite or reorder historical log entries — `log.md` is the timeline.
Bump `.llm-wiki/dataVersion.json` once at the end, because the wiki's content
graph materially changed (pages were removed and links were rewired).

## Why Normalization Matters

`normalize_wiki_ref_key` is the function that makes the index purge and the
wikilink purge safe. It collapses title-form and slug-form of the same page
(`KV Cache`, `kv-cache`, `kv_cache`, and `concepts/kv-cache.md` all reduce to
`kvcache`) but **preserves punctuation** other than whitespace, hyphen, and
underscore. The exact algorithm is in `references/cascade-cleanup.md` and
authoritatively in `llm-wiki-core`'s `references/conventions.md`.

The punctuation-preservation is what fixes a real substring false-positive
bug. A naive substring matcher deleting the source `ai` would also wipe
`[[OpenAI]]` and `[[AI Safety]]`, because the substring `ai` appears inside
both. The normalizer does not substr-match: it compares whole normalized
keys. `normalize_wiki_ref_key("ai")` is `ai`, while
`normalize_wiki_ref_key("OpenAI")` is `openai` and
`normalize_wiki_ref_key("AI Safety")` is `aisafety` — none of the latter two
equal `ai`, so the script leaves them alone. Always route index and wikilink
purging through `normalize_ref.py`; never hand-roll a substring replace,
however convenient it looks. The test suite in
`scripts/test_normalize_ref.py` pins this behavior with the `ai` /
`[[OpenAI]]` / `[[AI Safety]]` case.

## Pointers

- **Normalization rules, the three matching methods with worked examples, the
  shared-page preservation rule, and the two cleanup modes**: 
  `references/cascade-cleanup.md`.
- **`normalize_ref.py` CLI, `INDEX_ENTRY_RE`, `WIKILINK_RE`, and the
  `build_deleted_keys` helper**: the script's argparse is authoritative; the
  reference restates it for convenience.
- **Config resolution, frontmatter contract, page types, `index.md` /
  `log.md` formats, `dataVersion.json`**: `llm-wiki-core` and
  `references/conventions.md`.
- **Ingest cache CLI (`check` / `save` / `remove`) and the cache file shape**:
  `llm-wiki-ingest` and its `references/ingest-cache.md`.
- **Source-summary page naming, including the `author-year-slug` fallback
  rule**: `llm-wiki-ingest`'s `references/two-step-ingest.md`.
- **Merges, demotions, and stale-page archival that go beyond a single
  source's deletion**: this skill handles one source's cascade. Broader
  reorganization is a `llm-wiki-lint` `--fix` decision.
