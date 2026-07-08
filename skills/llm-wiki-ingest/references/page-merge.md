# Non-Overwriting Page Merge

The reference for how `llm-wiki-ingest` integrates a new source into entity and
concept pages that already exist. `SKILL.md` states the principle; this file
specifies the merge operations, the contradiction handling, and the frontmatter
updates. The merge is deliberately conservative: it grows pages, never shrinks
them, so a re-ingest or a conflicting source can never silently destroy
previously distilled knowledge.

## Principle

When the generation pass encounters an entity or concept that the analysis
marked as `mergeInto` (an existing page normalizes to the same slug), it merges
rather than overwrites. The existing page is the accumulator; the new source's
contribution is appended to it. The guiding rules:

- **Append new sections; never delete existing content.** A new source adds
  sections under new headings. Existing sections, prose, and callouts are
  preserved verbatim.
- **Union `sources[]`.** The existing page's `sources` list gains the new source
  slug (de-duplicated). Provenance only grows — a page never loses a cited
  source through merge.
- **Update `updated` date.** Bump `updated` to today's ISO date on any
  substantive merge. Leave `created` untouched (it records first authorship).
- **Note contradictions as "Tension" callouts, not overwrites.** When the new
  source tensions an existing claim, record the tension explicitly rather than
  replacing the claim.

## Merge Operations

### 1. Append new sections

For each section the analysis recommends adding to an existing page, append a
new `##` (or deeper) heading and its prose at the end of the page body (or at
the end of the most relevant existing section, if one is clearly the parent).
Do not insert into or rewrite existing sections. If a proposed section would
duplicate an existing heading, disambiguate the new heading (e.g. append the
source year) rather than merging the prose into the old section — duplication
under a distinct heading is preferable to silent conflation.

### 2. Union `sources[]`

```yaml
# before
sources: [raw/sources/karpathy-2024-llm-wiki.md]

# after merging a second source
sources: [raw/sources/karpathy-2024-llm-wiki.md, raw/sources/vaswani-2017-attention.md]
```

De-duplicate by normalized path. The order is append-order (oldest first), not
alphabetical, so the provenance chain reads chronologically. Never remove a
source during merge — even one the new source contradicts. Removal is a cleanup
operation (`llm-wiki-cleanup`), triggered only when a source is deleted from
`raw/`.

### 3. Update `related[]`

Add wikilinks from the new source's `connections` to the page's `related[]`
frontmatter, de-duplicated by normalized key. `related[]` represents strong,
editorial affinity, so only connections the analysis flagged as substantive are
added — not every co-mention. If `related[]` would grow beyond a handful of
entries, prefer inline wikilinks in the body over bloating the frontmatter list.

### 4. Update `updated` (and only `updated`)

```yaml
created: 2026-06-20   # untouched
updated: 2026-06-24   # bumped to today
```

`created` is set once at first authorship and never rewritten. `updated` is
bumped on every substantive merge. A merge that adds only a trivial `sources[]`
entry with no new prose still bumps `updated`, because provenance changed.

## Contradiction Handling — "Tension" Callouts

When the analysis flags a contradiction (a `contradictions` entry naming this
page), do NOT overwrite the existing claim with the new source's claim. Both
claims stay, and the contradiction is recorded as a callout so a reader (and a
future lint pass) can see the tension explicitly.

Use an Obsidian callout block of type `warning` or `tension`:

```markdown
> [!tension] Contradicts [[karpathy-2024-llm-wiki]]
> Vaswani et al. frame attention as the primary sequence-modeling mechanism,
> while Karpathy argues the KV cache is the load-bearing artifact for
> autoregressive decoding. The claims are not false of each other; they
> emphasize different layers of the same system.
```

Rules for tension callouts:

- **Name both sources.** The callout's body cites the existing page's source(s)
  and the new source by wikilink, so the tension is traceable to provenance on
  both sides.
- **Place the callout adjacent to the existing claim** it tensions, not in a
  separate "Contradictions" section at the end. Context matters; a tension read
  next to the claim it disputes is actionable, one orphaned at the bottom is not.
- **Describe, do not resolve.** The callout records the disagreement; it does
  not pick a winner. Resolution is a later synthesis (`wiki/synthesis/`) or a
  human editorial decision, not an ingest side-effect.
- **Append, never replace.** The original claim's prose is untouched. The
  callout is added content, consistent with the never-delete rule.

If the same pair of sources tensions on multiple claims, one callout per claim
(adjacent to each) is preferred over one omnibus callout — tensions are
addressed claim by claim.

## What the Merge Never Does

- **Never deletes existing sections, prose, or callouts.** Even if the new
  source supersedes them. Supersession is recorded as a tension or a new
  section, not as deletion.
- **Never rewrites existing frontmatter fields other than `sources`, `related`,
  and `updated`.** `title`, `tags`, `type`, `created`, `aliases`, and
  source-page-specific fields (`authors`, `year`, `url`, `venue`) are preserved
  as-is on the existing page. `tags` may be extended (union) only when the new
  source introduces a controlled-vocabulary tag the page lacks.
- **Never silently reconciles contradictions.** A disagreement is always a
  visible callout, never a quiet edit.
- **Never moves content between pages during merge.** Page-splitting and
  consolidation are `llm-wiki-lint` operations, performed deliberately and with
  a lint report, not as an ingest side-effect.

## New Page vs. Merge — the Decision

The analysis's `structure-recommendations` drives this. A new page is created
when:

- The slug is in `newPages`, AND
- No existing page in `wiki/entities/` or `wiki/concepts/` normalizes to the
  same key (per `normalize_wiki_ref_key` in `llm-wiki-core`).

Otherwise the contribution merges into the existing page that normalizes to the
same key. When unsure whether two slugs collide, normalize both and compare —
the normalization is case- and separator-insensitive, so `KV-Cache` and
`kv_cache` are the same page and must merge, not create a second file.
