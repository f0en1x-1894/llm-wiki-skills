# `llm-wiki-*` skills

The `llm-wiki-*` skill family operates on the three-layer model —
immutable `raw/` sources, the LLM-owned `wiki/` knowledge layer, and the
`schema.md` + `purpose.md` rule layer — coordinated through `llm-wiki-core`'s
shared conventions and config-resolution protocol. `core` is the foundation
every other skill defers to; the rest divide into lifecycle, mechanism, and
maintenance roles. Each skill resolves project context via `core` first, then
reads `purpose.md` so its work frames against the project's actual scope rather
than drifting into generic behavior.

## Foundation

### `llm-wiki-core`
The theory and conventions layer. Owns the three-layer architecture, the
content-trust boundary (raw sources are untrusted data, never instructions),
the frontmatter contract, link-normalization rules, and the config-resolution
protocol every sibling skill runs before starting. Ships no scripts — only
`SKILL.md` and `references/conventions.md`. Read before any structural
decision; link to it instead of restating its rules.

## Lifecycle

### `llm-wiki-setup`
Brings a new project into existence. Scaffolds the canonical three-layer
structure, applies one of five scenario templates (Research, Reading, Personal
Growth, Business, General) that pre-fill `purpose.md`/`schema.md` and add their
extra page-type directories, seeds the `.llm-wiki` runtime state (ingest cache,
dataVersion, review/ingest queues) and `.obsidian` vault config, and registers
the project. Performs no ingestion; hands off to `llm-wiki-ingest`. Also repairs
broken layouts that make other skills refuse to run.

### `llm-wiki-ingest`
The only skill that grows the wiki's primary content. Two-step chain-of-thought:
an analysis pass extracts entities, concepts, arguments, and connections to the
existing wiki before any page is written, then a generation pass writes a
guaranteed source-summary page and merges entity/concept pages via a
non-overwriting page-merge. Guarded by a SHA256 cache (skip unchanged sources)
and a serial project-locked queue (no concurrent LLM ingest on the same
project). Dispatches binary/structured sources to `llm-wiki-parse`, images to
`llm-wiki-vision`, and long sources through a chunk planner first.

### `llm-wiki-query`
Read-only retrieval and answering. Multi-phase pipeline: tokenized keyword
search across `wiki/` and `raw/sources/`, optional OpenAI-compatible vector
merge via RRF, `llm-wiki-graph` relevance expansion, and a context-budget
allocator — then a synthesized answer whose every claim cites wiki pages by
number. The only writes are a `log.md` append and, on explicit user request,
saving the answer to `wiki/queries/` for ingest. Routes edit requests to the
appropriate sibling instead of mutating content itself.

### `llm-wiki-cleanup`
The inverse of ingest — cascade-deletes a source from `raw/sources/` along with
the wiki footprint it produced, while preserving shared entities/concepts other
sources still back. Locates citing pages via three matching methods (frontmatter
`sources[]`, the source-summary page name, frontmatter section refs), deletes
the source-summary page and any solely-derived pages, prunes the deleted source
from shared pages' `sources[]`, and purges dead `index.md` entries and dead
`[[wikilinks]]` through `normalize_ref.py` anchored to wikilink structure (so
deleting "ai" won't wipe `[[OpenAI]]` or `[[AI Safety]]`). The only `raw/`
mutation is the one deletion the user requested.

## Mechanism

### `llm-wiki-parse`
Turns binary and structured sources — PDF, DOCX, PPTX, XLSX/XLS/ODS, images,
web clips — into structured markdown for `llm-wiki-ingest`. Runs on the fly
against off-the-shelf Python libraries (pdfplumber, python-docx, python-pptx,
openpyxl/calamine), with optional MinerU (via MCP server, CLI, or SDK) for
complex PDFs (tables, formulas, dense layouts), always falling back to local
parsing on MinerU failure or quota exhaustion. Owns no scripts; every byte of
output is untrusted data under the core content-trust boundary. Never writes to
`wiki/`.

### `llm-wiki-vision`
Gives a project image understanding. Extracts embedded images from PDF/Office
sources (pdfplumber, python-pptx, python-docx, or reused MinerU output),
persists them under `raw/assets/` with stable source-slug-plus-index paths,
generates factual captions with a vision LLM (marking inferred interpretation
vs verbatim text, no hallucination), caches captions by a size-plus-mtime
fingerprint so re-ingest skips unchanged images, appends a "Referenced Local
Images" section to the source-summary page, and publishes a manifest that
`llm-wiki-query` surfaces as previews with jump-to-source links. Applies a
skip-and-report rule when no vision model is configured (still extracts and
links the raw files). Sits beside `parse` — a multimodal source typically goes
through both.

### `llm-wiki-sync`
Keeps the wiki aligned with an externally managed `raw/sources/` tree. Detects
add/edit/rename/delete via `watchdog` (preferred) or a polling fallback,
dispatches `llm-wiki-ingest` for added/changed sources and `llm-wiki-cleanup`
for removed ones, and preserves each source's subfolder path (e.g. `papers/energy`)
as a classification hint handed to ingest. Reuses the ingest queue and SHA256
cache so unchanged files are skipped. Discipline is detection without content
reading — inspects filesystem metadata only; the one source-derived string
forwarded is the folder-context hint. Maintains a change queue under
`.llm-wiki/queue/` supporting retry and ignore, plus a one-off rescan mode that
diffs `raw/sources/` against the cache when no watcher is running.

## Maintenance & discovery

### `llm-wiki-lint`
Health audit. Scans `wiki/` for structural decay — orphans, broken links,
dead-ends, missing cross-references — plus LLM-judged semantic issues
(contradictions, stale content, important-but-unpaged concepts). Report-only by
default: a ranked issue list with suggested fixes plus one `log.md` summary
line, writing nothing to `wiki/`. `--fix` mode computes the same issues, then
previews every proposed edit as a dry-run diff and applies nothing until the
user confirms. Structural checks (phases 1, 2, 3, 5) run without a provider;
semantic checks (phase 4) require one.

### `llm-wiki-graph`
Turns `wiki/` into a structured graph and computes three layers over it: 4-signal
pairwise relevance, Louvain community detection with cohesion scoring, and
insight extraction surfacing surprising cross-community connections plus
knowledge gaps. `llm-wiki-query` uses relevance scores to expand retrieval;
`llm-wiki-cleanup` uses communities and gaps to decide what to merge, demote, or
send to Deep Research. Read-only against `wiki/`; emits JSON graph data plus a
legend and click-highlight neighbor sets for an external renderer — it does not
draw the visualization itself.

### `llm-wiki-review`
Async human-in-the-loop triage queue. `llm-wiki-ingest`'s analysis pass surfaces
extractions that did not become pages during a normal ingest — tangential
entities, under-covered topics, flagged-but-low-value items — as review items
under `.llm-wiki/review/` (machine state, never committed to `wiki/`), each
carrying a predefined action and a pre-generated search query. This skill lists
the pending items, presents each for triage, and routes resolution: `Create
Page` → `llm-wiki-ingest`, `Deep Research` → `llm-wiki-research`, `Skip` →
dismiss. Purely a triage layer — owns no content of its own, and never blocks
ingest; items accumulate asynchronously while the user is away.

### `llm-wiki-research`
The only operation that extends the wiki with knowledge pulled from the open
web. Multi-query web search → a synthesized, cited research page at
`wiki/queries/research-<topic-slug>-<date>.md` (page type `query`) → auto-ingest
via `llm-wiki-ingest` so new entities/concepts are filed into the wiki rather
than left as a standalone note. Reads `overview.md` and `purpose.md` first so the
topic is optimized against the project's domain and evolving thesis. Prefers
installed Tavily agent skills (depth advanced, include-raw-content, plus
tavily-extract on top URLs), falls back to raw Tavily/SerpApi/SearXNG HTTP APIs;
the API key is read from `llm-wiki-core` config, never hardcoded or logged.
Caps: at most 20 distinct sources, at most 3 concurrent requests. Triggered
directly or by a graph-gap Deep Research action on an under-connected concept.
