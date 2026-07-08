---
name: llm-wiki-ingest
description: This skill should be used when a user says "ingest this", "ingest all", "add to my wiki", "process this PDF/folder/URL", or drops files into raw/sources/. It performs two-step chain-of-thought ingest — an analysis pass that extracts entities, concepts, arguments, and connections to the existing wiki, then a generation pass that writes a guaranteed source-summary page and merges entity and concept pages via a non-overwriting page-merge — guarded by a SHA256 content cache and a serial project-locked queue. For multiple sources at once it runs as a serial batch of subagents, one ingest per source, so per-source context stays isolated in each subagent. It dispatches binary or structured sources to llm-wiki-parse, images to llm-wiki-vision (appending a Referenced Local Images section), and long sources through a chunk planner first, then distills and integrates knowledge across the whole wiki, updating the index, log, and overview.
---

# llm-wiki-ingest

The core operation skill that turns a source in `raw/` into interconnected
`wiki/` pages. Ingest is the only operation that grows the wiki's primary
content; every other `llm-wiki-*` skill either reads, repairs, or reorganizes
what ingest produced. It consumes the conventions and config from `llm-wiki-core`
and may dispatch parsing to `llm-wiki-parse` and image understanding to
`llm-wiki-vision`.

The defining discipline is the **two-step chain-of-thought**: never generate
wiki content in the same pass that reads the source. A separate analysis pass
forces the structure to be reasoned about before any page is written, which is
what keeps the wiki curated rather than a stream of summaries. Two guardrails
keep ingest idempotent and safe to retry: a SHA256 content cache that skips
re-ingestion of unchanged sources, and a serial queue that forbids concurrent
LLM ingest passes on the same project.

## Before You Start

Resolve project context before reading any source bytes. All of this is defined
authoritatively by `llm-wiki-core`; defer to it rather than restating.

1. **Resolve config.** Run the `llm-wiki-core` config-resolution walk-up protocol:
   find the project root (the directory holding both `purpose.md` and `schema.md`),
   locate runtime state at `<root>/.llm-wiki/`, and read `.llm-wiki/config.json`
   for the provider, model, `maxContextSize`, and the output `language`. If a
   required field is missing from both `config.json` and the environment, prompt
   the user — never guess a model or credential.
2. **Read the steering and structure files.** Read `purpose.md` (intent — what
   this wiki emphasizes, its key questions and current thesis) and `schema.md`
   (the mechanical rules — page types, naming, frontmatter contract). Read
   `purpose.md` on every ingest; it is what keeps distillation aligned with the
   project's evolving scope instead of drifting toward generic summarization.
3. **Read the navigation files.** Read `wiki/index.md` (the page catalog, to see
   what already exists and avoid duplicates), `wiki/log.md` (recent operations,
   tail the last few `## [` headers), and `wiki/overview.md` (the current
   high-level map, so new content is integrated against the existing shape
   rather than added in isolation).
4. **Compute the SHA256 and check the cache.** Hash the source's UTF-8 content
   and check the ingest cache before any LLM call. A cache hit short-circuits the
   entire two-step process. See the Algorithm Scripts section and
   `references/ingest-cache.md` for the exact CLI. The cache is the primary
   idempotency mechanism — without it, retrying a failed ingest would rewrite
   pages and double-log entries.

## Step 1 — Analyze (LLM)

Run a dedicated analysis pass over the source. Do not write any wiki page in
this pass. The output is a structured analysis (JSON-shaped) that the generation
pass consumes. Prompt structure and the exact JSON schema live in
`references/two-step-ingest.md`; the required keys are:

- **entities** — named, discrete things (people, organizations, products,
  places) worth their own page, each with a proposed slug and a one-line
  description.
- **concepts** — abstract ideas, methods, or frameworks, each with a proposed
  slug and description.
- **arguments** — the source's substantive claims and the reasoning behind them,
  distilled rather than quoted wholesale.
- **connections** — links from this source's entities/concepts/arguments to
  pages already in the wiki (found via the `index.md` read above). Each
  connection names the target page and the nature of the relationship.
- **contradictions** — places where this source's claims tension against an
  existing wiki page. These must not be silently overwritten; they become
  "Tension" callouts in Step 2 (see `references/page-merge.md`).
- **structure-recommendations** — which pages are new vs. which merge into
  existing ones, and a suggested reading order for the generated cluster.

Long sources (above the single-pass budget) are chunked first; each chunk gets
its own analysis capped at the per-chunk analysis budget, then the analyses are
digested into one. See `references/long-source-chunking.md`.

## Step 2 — Generate (LLM)

Consume the Step 1 analysis and write pages. This pass is the only one allowed
to mutate `wiki/`. Outputs, in order:

1. **Guaranteed source-summary page.** Always create `wiki/sources/<author-year-slug>.md`
   with `type: source` and the source-specific frontmatter (`authors`, `year`,
   `url`, `venue`) plus `sources[]` provenance pointing at the `raw/` document.
   This page exists for every ingest with no exception. If author or year cannot
   be determined, fall back to a stable descriptive slug (see the fallback rule
   in `references/two-step-ingest.md`) rather than skipping the page.
2. **Entity and concept pages, merged.** For each entity/concept in the analysis,
   either create a new page or merge into an existing one via the non-overwriting
   page-merge: append new sections, union `sources[]`, bump `updated`, never
   delete existing content. Record contradictions as "Tension" callouts, not as
   overwrites. Full merge rules are in `references/page-merge.md`.
3. **Update index, log, overview.** Add or update `wiki/index.md` lines for every
   page touched. Append a dated `## [YYYY-MM-DD] ingest | <subject>` entry to
   `wiki/log.md` (never rewrite history). Regenerate `wiki/overview.md` because
   the wiki's shape changed. Bump `.llm-wiki/dataVersion.json`.
4. **Emit review items.** When the source is substantial, emit review items with
   predefined actions only — `Create Page`, `Deep Research`, or `Skip` — each
   carrying a pre-generated search query. Review items are not written into
   `wiki/`; they are surfaced to the user for triage. The trigger thresholds
   (`REVIEW_STAGE_MIN_SIGNAL_CHARS`, `REVIEW_STAGE_MIN_FILE_BLOCKS`) gate this
   stage so trivial sources do not produce noise. See `references/two-step-ingest.md`.

All generated prose is written in the configured project `language`, regardless
of the source's original language.

## Focused Page Creation

The source-file two-step flow above is ingest's default entry point, but ingest
also accepts a **focused single-page handoff** — one page created on demand,
distinct from a full source ingest. This is the contract `llm-wiki-review` relies
on: when a user resolves a review item's `Create Page` action, the review skill
hands the item to `llm-wiki-ingest` rather than re-running a raw source through
the two-step flow.

The handoff carries three fields (mirroring the review item shape):

- **`title`** — the proposed page title. Slugify it to kebab-case for the page
  filename, per `schema.md`.
- **`source`** — provenance: the `raw/sources/` path or source slug whose ingest
  analysis emitted the review item. The created page lists this in its
  `sources[]` frontmatter so the page stays traceable to its origin.
- **`searchQueries`** — a non-empty list of pre-generated seed queries. Use them
  as supporting-material seeds (multi-query retrieval for citations), not as a
  re-optimization prompt.

Behavior:

- Create **one** page in the appropriate `wiki/` subdirectory (entity / concept /
  synthesis / etc., chosen from the title and the review item's context), with
  `sources[]` pointing at the item's `source`. Do **not** create a
  `wiki/sources/<author-year-slug>.md` source-summary page and do **not** run the
  full analysis-then-generation over a raw file — this is a targeted generation
  pass from the title + provenance + seed queries, not a source ingest.
- Still acquire the serial project lock, write in the configured `language`, and
  merge into any existing page of the same slug via the non-overwriting
  page-merge (`references/page-merge.md`). Update `index.md`, `log.md`,
  `overview.md`, and bump `dataVersion.json` as in Step 2.
- Once the page is written and verified, mark the review item `resolved` (the
  review skill owns the state file at `.llm-wiki/review/<id>.json`).

This entry point is the only way a single page enters the wiki outside of a full
source ingest; `llm-wiki-review` is its sole caller.

## Algorithm Scripts

Two scripts handle the deterministic, non-LLM parts of ingest. They are the
source of truth for their behavior — the prose here summarizes; the script
argparse is authoritative.

**SHA256 ingest cache** — `python llm-wiki-ingest/scripts/ingest_cache.py {check|save|remove} ...`

- `check` returns whether a source is already ingested. A hit requires the SHA256
  to match AND every previously-written file to still exist on disk (stale-file
  invalidation). Run `check` in Before You Start; on a hit, skip the LLM passes.
- `save` records the hash, timestamp, and `filesWritten` list after a successful
  generation pass. Run it once the pages are written and verified.
- `remove` deletes a source's cache entry (used when a source is purged).

Exact flags and the cache file shape are in `references/ingest-cache.md`.

**Long-source chunk planner** — `python llm-wiki-ingest/scripts/chunk_source.py --chars <n> [--max-ctx <n>] [--stable-context-length <n>]`

Returns a JSON plan: whether chunking is needed, the per-chunk analysis cap, the
digest budget, and the chunk boundaries. The single-pass threshold is a dynamic
`sourceBudget` derived from `--max-ctx` (default 204800) and
`--stable-context-length` (default 12000), not a fixed 300000. Run it before
Step 1 whenever a source exceeds the single-pass budget. The `LONG_SOURCE_*`
constants, the dynamic budget formula, and the no-chunk / single-pass / chunked
decision tree are in `references/long-source-chunking.md`.

## Dispatch

Not every source is plain text. Route by type before entering the two-step flow:

- **Binary or structured documents** (PDFs, office formats, structured exports)
  → dispatch extraction to `llm-wiki-parse`, which returns clean markdown plus
  structural metadata. Then run the two-step flow over the parsed markdown.
- **Images** → dispatch understanding to `llm-wiki-vision`. Append a
  **"Referenced Local Images"** section to the source-summary page listing each
  image's path and a one-line description, so image provenance is traceable.
- **Long sources** (above the single-pass budget) → run the chunk planner first,
  analyze each chunk within its analysis cap, digest the per-chunk analyses, then
  generate from the digested analysis. Never feed an over-budget source into a
  single LLM pass.

A source may need more than one dispatch (e.g. a PDF with embedded images goes
through `llm-wiki-parse` then `llm-wiki-vision`). Compose them; the two-step
flow always runs last, over the unified text.

## Queue Discipline

Ingest is serialized per project to keep the wiki consistent and to avoid
concurrent LLM calls racing on the same pages.

- **Serial, project-locked.** Only one ingest pass runs at a time per project.
  The persistent queue lives under `<root>/.llm-wiki/queue/`. Acquire the project
  lock before starting; release it after the cache is saved.
- **Retry up to three times.** A failed pass (LLM error, interrupted write) is
  retried up to three times before being marked failed and surfaced to the user.
  Because the cache is only saved after success, a failed retry leaves the wiki
  in its pre-ingest state — no half-written cluster.
- **Cancelable.** A queued or in-flight job can be canceled; cancellation does
  not commit partial writes.
- **No concurrent LLM calls.** The queue enforces one LLM ingest pass at a time.
  Analysis and generation are sequential within a single job; they are never
  parallelized even across chunks (chunks are analyzed in sequence, then
  digested).
- **Output language is the configured language.** Every page the generation pass
  writes is in `config.json`'s `language`, not the source's language.
- **Save cache after success.** The final step of a successful job is
  `ingest_cache.py save` with the `filesWritten` list. Until this runs, the
  source is not considered ingested and a retry will redo the work.

## Batch Ingest

When a request targets multiple sources at once ("ingest all of raw/sources/",
"process this folder", or `raw/sources/` has accumulated un-ingested files),
orchestrate the sources as a serial batch rather than ingesting them all in one
context. The batch driver is a thin loop; each source is ingested by a fresh
subagent that follows this skill end-to-end (Before You Start -> cache check ->
two-step flow -> save cache) for its one assigned source. The driver holds only
the candidate list and per-source summaries — never source text, analysis JSON,
or page contents — so batch ingest does not accumulate per-source context in the
orchestrator.

The hard rule is **serial dispatch**: spawn one subagent, wait for it to finish
and save its cache, then spawn the next. Never run ingest subagents in
parallel. The Queue Discipline above forbids concurrent ingest passes; parallel
subagents would race on shared entity pages (merge collisions) and on the shared
navigation files (`index.md` / `log.md` / `overview.md` / `dataVersion.json`),
and the project lock is procedural so nothing would actually block them.
Sequential dispatch is also what preserves incremental integration: each
subagent reads the wiki as the previous one left it.

The full procedure — discovering un-ingested sources in `raw/sources/`, the
subagent contract, progress and failure handling, and the deferred
parallel-analysis variant — is in `references/batch-orchestration.md`.
