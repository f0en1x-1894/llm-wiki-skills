# Two-Step Chain-of-Thought Ingest

The reference for the analysis-then-generation structure that defines
`llm-wiki-ingest`. `SKILL.md` states the discipline at a high level; this file
specifies the prompt structure, the analysis JSON schema, the generation-pass
outputs, the guaranteed source-summary fallback, language-aware output, and the
review-stage trigger thresholds.

The load-bearing rule: **analysis and generation are separate LLM passes.** They
are never fused into one call. Analysis reasons about structure without the
pressure to emit prose; generation consumes that structure and writes pages. The
handoff between them is the analysis JSON.

## Step 1 — Analysis Pass

Feed the source (or the digested chunk analysis for long sources — see
`long-source-chunking.md`) to the LLM with a prompt that asks only for a
structured analysis, explicitly forbidding page writes. The analysis is returned
as JSON with the keys below. Every key is required; an empty list is a valid
value when the source genuinely has none of that category, but the key must be
present so the generation pass can rely on the schema.

### Analysis JSON schema

```json
{
  "entities": [
    { "slug": "andrej-karpathy", "name": "Andrej Karpathy",
      "description": "one-line description; what this entity is" }
  ],
  "concepts": [
    { "slug": "kv-cache", "name": "KV Cache",
      "description": "one-line description of the concept" }
  ],
  "arguments": [
    { "claim": "the substantive claim", "reasoning": "why the source argues this" }
  ],
  "connections": [
    { "target": "rag-vs-wiki", "nature": "how this source relates to that page" }
  ],
  "contradictions": [
    { "target": "kv-cache", "tension": "where this source disagrees, and how" }
  ],
  "structure-recommendations": {
    "newPages": ["slug-a", "slug-b"],
    "mergeInto": [{ "slug": "kv-cache", "sections": ["new section name"] }],
    "readingOrder": ["source-summary-slug", "kv-cache", "rag-vs-wiki"]
  }
}
```

### Key semantics

- **entities / concepts** — each carries a proposed kebab-case `slug` and a
  one-line `description`. The slug must follow the naming rules in
  `llm-wiki-core` (entities use the subject's official name slugified; concepts
  use a descriptive slug). The generation pass may adjust a slug only to resolve
  a collision with an existing page.
- **arguments** — the source's substantive claims with their reasoning, distilled
  rather than quoted. These seed the body prose of the source-summary page and
  any concept pages they belong to.
- **connections** — each names an existing wiki page (by slug, discovered from
  the `index.md` read in Before You Start) and the nature of the relationship.
  These drive `related[]` frontmatter and inline wikilinks in Step 2.
- **contradictions** — places where this source tensions an existing page. These
  must NOT cause an overwrite. They become "Tension" callouts in Step 2 (see
  `page-merge.md`).
- **structure-recommendations** — the merge plan: which pages are created fresh
  vs. merged into existing ones, plus a suggested reading order for the resulting
  cluster. This is what lets the generation pass append rather than rewrite.

## Step 2 — Generation Pass

Consume the analysis JSON and write pages. This is the only pass allowed to
mutate `wiki/`. Produce, in order:

1. **Source-summary page** — always created (see the fallback rule below).
2. **Entity and concept pages** — new pages created, existing pages merged via
   the non-overwriting page-merge (`page-merge.md`).
3. **Navigation updates** — `index.md` lines added/updated, a `log.md` entry
   appended, `overview.md` regenerated, `dataVersion.json` bumped.
4. **Review items** — emitted only when the source is substantial (see
   thresholds below); written to the review surface, not into `wiki/`.

### Generation-pass outputs

| Output | Where | Notes |
|--------|-------|-------|
| Source-summary page | `wiki/sources/<author-year-slug>.md` | Guaranteed; `type: source` + source frontmatter. |
| New entity pages | `wiki/entities/<slug>.md` | Created only when `structure-recommendations.newPages` lists them and no existing page normalizes to that slug. |
| Merged entity/concept pages | existing `wiki/{entities,concepts}/<slug>.md` | Non-overwriting append; union `sources[]`; bump `updated`. |
| `index.md` updates | `wiki/index.md` | One line per page touched, under the right type heading. |
| `log.md` entry | `wiki/log.md` | `## [YYYY-MM-DD] ingest \| <subject>` with bullets; append-only. |
| `overview.md` | `wiki/overview.md` | Regenerated (it is a derived artifact). |
| Review items | review surface (not `wiki/`) | Predefined actions + pre-generated search queries. |

### Review items

Review items are surfaced to the user for triage; they are not committed to the
wiki. Each item has exactly one of three predefined actions and a pre-generated
search query the user can run later:

- **Create Page** — a page worth writing that did not fit this ingest (e.g. a
  tangential entity that would bloat the cluster). The query finds supporting
  material.
- **Deep Research** — a topic this source touches but does not cover; warrants a
  multi-source research pass. The query seeds it.
- **Skip** — an extraction the analysis flagged but that does not merit a page.
  Recorded so the decision is visible, not silently dropped.

No other actions are permitted. The search query is pre-generated (not deferred
to the user) so triage is one click.

## Guaranteed Source-Summary Fallback Rule

The source-summary page is created on every ingest with no exception. It is the
provenance anchor: every entity/concept page that draws on this source lists it
in `sources[]`, and removing the source later re-evaluates those pages.

The filename is `wiki/sources/<author-year-slug>.md` per `llm-wiki-core`. When
author or year cannot be determined from the source, fall back rather than skip:

- **Author known, year unknown** — use `<author>-nd-<slug>.md` (`nd` = no date).
- **Author unknown, year known** — use `<source-year>-<slug>.md` with a stable
  descriptive slug derived from the title.
- **Both unknown** — use a stable descriptive slug alone, e.g.
  `untitled-llm-wiki-notes.md`. Prefer a slug derived from the source filename
  or title over a generic placeholder.

The fallback slug must still be kebab-case and unique within `wiki/sources/`. If
it collides with an existing page, disambiguate by appending a short hash of the
source path. The source page's frontmatter omits `authors`/`year`/`url`/`venue`
only when genuinely unknown — never invent values to fill the filename.

## Language-Aware Output

Every page the generation pass writes is in the configured project `language`
(from `config.json`, e.g. `en`, `zh`, `ja`), regardless of the source's original
language. This applies to:

- Page titles (translated, with the original-language term kept as an `alias`
  when it aids lookup).
- Body prose, section headings, and "Tension" callout text.
- The `log.md` entry's subject and bullets.
- `overview.md` narrative.

Names of people, organizations, and proper nouns are preserved in their
canonical form (the entity's `name`); the surrounding prose is translated.
Entity/concept slugs remain kebab-case derived from the canonical name — do not
translate slugs, since links resolve by normalized key and a translated slug
would break existing references. Quotations from the source are kept in the
original language when the source is not in the output language, with a
translated gloss in parentheses where needed for comprehension.

## Review-Stage Trigger Thresholds

Review items are emitted only when the source is substantial, so trivial sources
(a one-paragraph note, a single image) do not generate triage noise. Emit the
review stage when EITHER threshold is met:

- `REVIEW_STAGE_MIN_SIGNAL_CHARS = 10000` — the source's parsed text is at least
  10,000 characters.
- `REVIEW_STAGE_MIN_FILE_BLOCKS = 4` — the source decomposes into at least four
  distinct content blocks (sections, chunks, or parsed sub-documents).

When neither threshold is met, skip the review stage entirely and record a
single `log.md` bullet noting the source was below the review threshold. When
either is met, emit review items for every `Create Page` / `Deep Research`
candidate the analysis surfaced, plus an explicit `Skip` entry for each
extraction the analysis recommended dropping.

These thresholds are deliberately character- and block-based (not token-based)
so they are computable without an LLM call, consistent with the cache and chunk
planner scripts which also operate on character counts.
