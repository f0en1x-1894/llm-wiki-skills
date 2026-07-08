---
name: llm-wiki-research
description: This skill autonomously researches a topic via multi-query web search and synthesizes findings into a dated research page under wiki/queries/ (page type query) with wikilinks to existing pages, then auto-ingests via llm-wiki-ingest so new entities and concepts are filed into the wiki rather than left as a standalone note. It should be used when the user says "research X", "deep dive on Y", "find everything about Z", requests autonomous deep research on a topic, or invokes the graph-gap Deep Research action on an under-connected concept. It reads overview.md and purpose.md first so the topic is optimized against the project's domain and evolving thesis rather than treated as generic keywords. Search prefers installed Tavily agent skills (tavily-search with depth advanced and include-raw-content, plus tavily-extract on top URLs) and falls back to raw Tavily/SerpApi/SearXNG HTTP APIs; the API key is read from llm-wiki-core config, never hardcoded or logged.
---

# llm-wiki-research

The autonomous deep-research operation skill for the `llm-wiki-*` family. Given a
topic — or a graph-gap Deep Research action on an under-connected concept surfaced
by `llm-wiki-graph` — run a multi-query web search, synthesize a cited research
page into `wiki/queries/`, and hand it to `llm-wiki-ingest` so the new knowledge is
filed as entities and concepts rather than left as a standalone note. Research is
the only operation that extends the wiki with knowledge pulled from the open web;
ingest grows the wiki from sources already in `raw/`, query reads what is there,
and research fills the gaps the existing sources do not cover.

Resolve the project root, `purpose.md`, `schema.md`, and LLM provider config via
`llm-wiki-core`'s config-resolution protocol before starting. The search-provider
API key (`TAVILY_API_KEY`, or the SerpApi/SearXNG equivalent) is read from
`.llm-wiki/config.json` or the environment — never hardcode it, never log its value.

## Contract

- **Reads:** `wiki/overview.md`, `purpose.md`, `schema.md`, `wiki/index.md` (existing
  pages, for cross-linking and to avoid duplicating already-covered ground),
  `wiki/log.md`, and `llm-wiki-core` config.
- **Writes:** exactly one research page at
  `wiki/queries/research-<topic-slug>-<date>.md` (page type `query`), plus a
  `wiki/log.md` append. Entity and concept extraction is delegated to
  `llm-wiki-ingest` in the final step — never write entity or concept pages
  directly from this skill.
- **External calls:** web search and full-text extraction through the configured
  search provider.
- **Caps:** at most 20 distinct sources cited on the research page; at most 3
  concurrent search/extract requests in flight at any time.

## Step 1 — Read context (overview + purpose)

Read `purpose.md` and `wiki/overview.md` first, every run. `purpose.md` is the
steering document — the project's goals, key questions, scope, and evolving
thesis — and it is what makes the topic optimization in Step 2 domain-aware
rather than a generic keyword expansion. `wiki/overview.md` is the current high-level
map of the wiki; reading it reveals which facets of the topic are already covered
(so research does not re-derive them) and which are thin or absent (so research
targets the gaps). Read `schema.md` for the page-type and frontmatter contract the
research page must satisfy, and `wiki/index.md` for the existing page slugs the
synthesis will cross-link to.

If the topic arrived from a graph-gap Deep Research action, the triggering concept
and its under-connected neighbors are the starting context — read the concept page
and note the missing links research should aim to establish.

## Step 2 — Optimize the topic into angles and queries

Expand the raw topic into 3–5 distinct research angles, each backed by 2–3
concrete search queries. Optimize against the project's domain and thesis (from
Step 1), not against generic keyword volume — a topic like "transformer attention"
in a wiki about inference optimization should produce angles around KV-cache
implications and attention-sparse variants, not a survey of every attention paper.

For each angle, derive queries that:

- Vary phrasing and specificity — a broad definitional query, a comparative query,
  and a recent-results query.
- Target the facet the angle is meant to illuminate, so the source set spans the
  topic rather than clustering on one facet.
- Use the wiki's working language unless the project's domain is better served by
  another language (e.g., English for frontier ML research), matching the
  `language` field in config.

Keep the angle list to 3–5 and the total query count to roughly 6–15. More angles
dilute synthesis; fewer leave blind spots. Record the angles and their queries —
they become the structure of the research page and the `sources` map.

## Step 3 — Multi-query web search

Run the queries from Step 2. Prefer installed Tavily agent skills over
reimplementing the HTTP call — they are purpose-built for AI coding agents and
cover exactly the search + full-text-extract loop this skill needs.

### Preferred path — Tavily agent skills

Check for installed `tavily-*` skills (the agent invokes them via `/tavily-*`
commands or auto-dispatches). If present:

- Run `/tavily-search --depth advanced --include-raw-content --max-results <n>`
  for each query (or batched). `--depth advanced` returns deeper, more relevant
  results; `--include-raw-content` attaches page content so a follow-up extract
  can be skipped for shorter pages.
- Run `/tavily-extract` on the top URLs returned by search to pull clean,
  untruncated markdown — matching the "full-text extraction, no truncation"
  requirement. `--query <focused sub-question>` returns query-focused chunks when
  a page is large.
- Use `/tavily-map` and `/tavily-crawl` when a whole site (e.g., a documentation
  root) is the target for one angle.
- `/tavily-research` is an alternative end-to-end path that produces a cited
  report directly — usable for the synthesis step on narrow topics. For broad
  topics, prefer the search+extract loop so the synthesis pass stays under this
  skill's control and cross-links to the existing wiki.

| Tavily skill | Research step |
|---|---|
| `tavily-search` | Step 3 multi-query search; `--depth advanced`, `--include-raw-content`, `--max-results`, `--topic`, `--time-range`, domain filters |
| `tavily-extract` | Step 3 full-text extraction (no truncation); `--query` for focused chunks |
| `tavily-map` / `tavily-crawl` | Discover/extract across a whole site |
| `tavily-research` | Alternative cited-report path for the synthesis step |
| `tavily-best-practices` | Reference for production-ready Tavily integration |

Install with `npx skills add tavily-ai/skills --all` (or `--skill tavily-search`).
Do not re-document the Tavily skills here — defer to the installed `tavily-*`
skill files for flag detail.

### Fallback path — raw HTTP API

When the Tavily skills are not installed, call the configured provider's HTTP API
directly (as the upstream llm_wiki does): Tavily's `/search` and `/extract`
endpoints, SerpApi's structured-results endpoint, or a self-hosted SearXNG
instance. Regardless of provider, extract full text from each result URL — no
truncation, no snippet-only summaries — and dedupe by canonical URL.

### Caps and concurrency

Cap the distinct sources cited on the final page at 20; once 20 unique, full-text
sources are gathered, stop searching remaining queries for that angle. Run at most
3 search or extract requests concurrently — batch the rest. The 20-source cap and
3-concurrent limit apply regardless of provider.

Read `TAVILY_API_KEY` (or the SerpApi/SearXNG equivalent) from `llm-wiki-core`
config resolution — never hardcode, never echo, never log the key value.

## Step 4 — Confirmation dialog

Present an editable confirmation dialog before synthesizing. Show the optimized
topic, the 3–5 angles with their queries, and a compact list of the gathered
sources (title, URL, one-line relevance). The dialog is the gate between the
(relatively cheap) search and the (expensive, wiki-writing) synthesis — do not
synthesize until the user confirms.

Allow the user to:

- **Refine the topic** — narrow, broaden, or reframe it. Reframing restarts at
  Step 2 with the new topic, reusing already-gathered sources where they still
  apply.
- **Edit the queries** — add, remove, or rephrase per angle. Editing queries
  re-runs Step 3 for the changed angles only, merging new sources into the
  existing set (deduped by URL, still capped at 20).
- **Drop or pin sources** — remove a low-relevance source, or pin a must-include
  source so it survives the 20-cap.
- **Confirm** — proceed to Step 5 with the current topic, angles, and source set.

If the user confirms without changes, proceed directly to synthesis.

## Step 5 — Synthesize the research page

Consume the confirmed angles, queries, and full-text sources and synthesize one
research page. Write it to `wiki/queries/research-<topic-slug>-<date>.md` using
the `query` page type and frontmatter contract from `llm-wiki-core` (`type:
query`, `title`, `tags`, `related`, `sources`, `created`, `updated`). The slug is
a kebab-case rendering of the topic; the date is the ISO date of the run, so
re-researching the same topic on different days produces distinct, comparable
pages rather than overwriting.

Structure the page body by angle (the Step 2 angles become the page's sections),
and within each angle synthesize across the sources rather than pasting summaries:

- Lead with the angle's conclusion, then the evidence and reasoning that support
  it, citing sources by number.
- Cross-link liberally with `[[wikilinks]]` to existing entity, concept, source,
  and synthesis pages discovered in Step 1's `index.md` read. Cross-linking here
  is what lets the auto-ingest in Step 6 merge new entities into existing pages
  instead of creating duplicates.
- Where a source tensions against an existing wiki page, surface it as a
  "Tension" callout rather than silently overwriting — the same discipline
  `llm-wiki-ingest` enforces.
- Append a numbered **Sources** list (the 20-cap set) with title, URL, and access
  date, so every claim is traceable.

Keep the synthesis in the wiki's working language unless the topic is better
served by another language. Do not write entity or concept pages here — that is
Step 6's job.

## Step 6 — Auto-ingest

Hand the finished research page to `llm-wiki-ingest` for proper filing. Ingest
runs its two-step chain-of-thought (analyze, then generate) over the research
page, extracts the entities and concepts it introduces, and merges them into
existing pages or creates new ones via the non-overwriting page-merge — guarded
by the SHA256 content cache and the serial project-locked queue. This is the step
that turns the standalone research page into interconnected wiki knowledge:
without it, the research page is an island; with it, the entities and concepts it
surfaces become first-class, cross-linked wiki pages.

Because ingest's queue is serial and project-locked, do not attempt to write
entity/concept pages concurrently from this skill — defer entirely to ingest.
Append the research run to `wiki/log.md` (ingest also logs, but the research
operation records its own entry noting the topic, source count, and the
research-page slug).

## Step 7 — Think display and concurrency

- **Optional `<think>` display.** The topic-optimization (Step 2) and synthesis
  (Step 5) passes may emit a `<think>` reasoning block. Surface it to the user
  for transparency on request, or by default if the project config opts in;
  suppress it when the user wants concise output. Never write a `<think>` block
  into the wiki page itself — it is ephemeral reasoning, not knowledge.
- **Concurrency ≤ 3.** The 3-concurrent cap from Step 3 applies to the whole run:
  search requests, extract requests, and any `/tavily-research` end-to-end call
  count against it. If a `/tavily-research` call is in flight, hold further
  search/extract requests until a slot frees.

## Provider Notes

- **Provider-agnostic.** The upstream llm_wiki project calls Tavily, SerpApi, or
  SearXNG JSON APIs directly; this skill mirrors that provider-agnostic stance.
  Only Tavily ships purpose-built agent skills, so treat SerpApi and SearXNG as
  raw-API paths — same 20-source cap, same 3-concurrent limit, same
  full-text-no-truncation requirement.
- **API key.** Whatever the provider, the key is read from `llm-wiki-core` config
  resolution (`.llm-wiki/config.json` or the environment). Never hardcode, never
  log.
- **Full text, no truncation.** Every cited source is backed by its full
  extracted text in the synthesis context, not a snippet. Snippet-only sources
  are dropped before synthesis.

## Pointers

- **Config resolution, page-type contract, frontmatter fields, link
  normalization:** `llm-wiki-core`.
- **Two-step ingest, page-merge, SHA256 cache, serial queue:** `llm-wiki-ingest`.
- **Graph-gap detection and the Deep Research action:** `llm-wiki-graph`.
- **Tavily agent skill flags and installation:** the installed `tavily-search`,
  `tavily-extract`, `tavily-map`, `tavily-crawl`, `tavily-research`, and
  `tavily-best-practices` skill files; install with `npx skills add tavily-ai/skills`.
