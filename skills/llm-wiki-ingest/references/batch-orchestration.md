# Batch Orchestration

The reference for how `llm-wiki-ingest` processes many sources at once.
`SKILL.md` names the batch mode; this file specifies discovery, the serial
subagent dispatch loop, the subagent contract, progress and failure handling,
and the deferred parallel-analysis variant. It defers to the single-source flow
(`SKILL.md` Before You Start / Step 1 / Step 2) and the Queue Discipline for
everything those already define — batch only adds orchestration around them.

The load-bearing rule: **one ingest subagent at a time, never parallel.** The
driver is a thin serializer; the subagents do the real work, each a complete
single-source ingest. The point of batching via subagents is context isolation -
the orchestrator never holds source text, analysis JSON, or page contents — not
throughput. Throughput gains would require parallelism, which the serial queue
forbids.

## When to Batch

Batch mode triggers when a request targets multiple sources, including:

- "ingest all of raw/sources/", "process this folder", "add everything in raw/"
- A user drops many files into `raw/sources/` at once
- `raw/sources/` has accumulated un-ingested files between sessions

A single explicit source ("ingest this PDF") stays on the single-source flow;
batch is only for N > 1.

## Discovery

Enumerate the candidate set before dispatching any subagent.

1. **List `raw/sources/`.** Every file under `raw/sources/` is a candidate. Order
   deterministically (e.g. alphabetical by path) so re-runs are reproducible. Do
   not recurse into `raw/assets/` — assets are referenced by sources, not
   ingested as sources.
2. **Optionally pre-filter plain-text sources via the cache.** For each
   candidate whose type is plain text or markdown (cheap to tell by extension),
   run `ingest_cache.py check --project <root> --source <path>
   --content-file <path>`. A hit means the source is already ingested — drop it
   from the queue without spawning a subagent. This is an optimization, not a
   correctness requirement. Binary/structured sources (PDFs, office formats)
   cannot be cheaply checked, because the cache hashes the **parsed** text, not
   the raw bytes (`references/ingest-cache.md`); do not pre-filter them — queue
   them and let the subagent's own cache check short-circuit on a hit.
3. **The subagent's cache check remains authoritative.** Whether or not the
   driver pre-filtered, every spawned subagent runs `ingest_cache.py check` in
   its own Before You Start, per `SKILL.md`. The driver's pre-filter only avoids
   spawning a subagent for a known hit; it never overrides a miss.

The output of discovery is an ordered candidate list. The driver does not read
any candidate's contents at this stage — that is the subagent's job.

## Dispatch (Serial)

For each candidate, in order:

1. **Spawn one subagent** for that single source. The subagent's prompt carries:
   - The project root (or an instruction to resolve it via the `llm-wiki-core`
     walk-up protocol).
   - The single source path to ingest.
   - An instruction to load and follow `llm-wiki-ingest` (SKILL.md and its
     references) end-to-end for that source: Before You Start -> cache check ->
     two-step flow (Dispatch, Algorithm Scripts, page-merge as needed) ->
     `ingest_cache.py save`. The subagent IS an ingest run; the driver does not
     restate the ingest procedure.
   - The required return shape (below).
2. **Wait for it to finish.** Do not spawn the next subagent until the current
   one has returned AND, on success, confirmed it ran `ingest_cache.py save`.
   This wait is the serialization point — it is what enforces the Queue
   Discipline when the driver, not a script, owns the lock.
3. **Collect the short summary, then proceed.** Record the outcome and move on.

Never have two ingest subagents alive at the same time. The serial queue is
procedural (`.llm-wiki/queue/`, no mutex script in `scripts/`); the driver is
the only thing actually enforcing one-at-a-time, so a parallel spawn would just
race.

### Why Parallel Is Unsafe

- **Merge races.** Two sources that both touch the same entity/concept page
  (two papers citing the same person or concept) would append to it
  concurrently. The non-overwriting page-merge (`references/page-merge.md`)
  assumes a single writer; the second writer would either clobber the first's
  append or read the pre-first-write page and lose the first's contribution.
- **Shared navigation files.** Every ingest appends to `log.md`, regenerates
  `overview.md`, updates `index.md`, and bumps `dataVersion.json` (a single
  integer). Concurrent writers corrupt all four.
- **Stale reads.** A subagent's Before-You-Start reads `index.md` / `overview.md`
  to find connections and avoid duplicates. If two run at once, the second may
  read the pre-first-write snapshot and create a duplicate of a page the first
  just made.
- **No real mutex.** The project lock is an LLM-followed discipline, not a file
  lock; parallel subagents cannot block each other.

## Subagent Contract

Each subagent returns a short summary ONLY — never the generated page contents,
the analysis JSON, or the source text. Returning those defeats the context
isolation that is the whole reason for batching via subagents. Required shape:

```json
{
  "source": "raw/sources/<path>",
  "outcome": "hit" | "ingested" | "failed",
  "filesWritten": ["wiki/sources/...", "wiki/concepts/..."],
  "error": "short reason, only when outcome=failed"
}
```

- `hit` — the cache check short-circuited; no pages written.
- `ingested` — the two-step flow ran and the cache was saved.
- `failed` — the subagent exhausted its three retries (per Queue Discipline)
  without saving the cache. Because the cache is only saved on success, a failed
  source leaves the wiki in its pre-ingest state — no half-written cluster.

The subagent handles dispatch internally per `SKILL.md` Dispatch (binary ->
`llm-wiki-parse`, image -> `llm-wiki-vision`, long source -> chunk planner). The
driver does not need to know the source type.

## Progress and Failure Handling

- **After each subagent returns**, report progress to the user: `X/N` done, the
  source, and the outcome. Keep it to one line; do not dump file contents.
- **On `failed`**, record the source and the short error, then continue to the
  next candidate. The driver does NOT retry the source itself — the three-retry
  discipline lives inside the subagent (Queue Discipline). Surfacing the failure
  for later triage is the driver's only responsibility.
- **On `hit`**, count it as done with no pages written.
- **Resume safety.** Because each successful ingest saves its own cache entry, a
  batch interrupted partway can be re-run as-is: discovery re-enumerates
  `raw/sources/`, the already-ingested sources short-circuit (cache hit,
  optionally pre-filtered by the driver), and only the remaining sources
  dispatch. No special resume state is needed — the cache IS the resume state.

## Context Budget

The driver's context holds only:

- The ordered candidate list (paths).
- One short summary per completed source (the JSON above; `filesWritten` may be
  reduced to a count if the full list is not needed).

It never holds source text, analysis JSON, generated pages, or the navigation
files' contents. That is what makes batch ingest of many sources tractable: the
per-source context cost is paid inside a subagent that is torn down after each
source, not accumulated in the orchestrator.

## Cross-Source Integration Is Preserved

Sequential dispatch is what keeps the wiki curated across sources, not just
within one. Each subagent's Before-You-Start reads the current `index.md`,
`overview.md`, and existing entity/concept pages, so it integrates against the
wiki as the previous source left it: connections link to pages that now exist,
merges append to pages the previous source created or extended, and
contradictions become Tension callouts against the current state. Parallel
dispatch would break this (stale reads, lost merges); serial dispatch preserves
it without any extra coordination.

## Deferred Variant — Parallel Analysis, Serial Generation

A future optimization, not the default: run Step 1 (analysis, read-only) across
sources in parallel, then run Step 2 (generation, mutates `wiki/`) serially.
Analysis does not touch `wiki/`, so concurrent analysis passes are race-safe;
each analysis JSON could be spilled to `.llm-wiki/analysis/<source>.json` so the
driver still holds no per-source content, and a serial generation subagent
reads its analysis from disk.

This is deferred because:

- It deviates from the skill's rule that analysis and generation are sequential
  within a single job (`references/two-step-ingest.md`).
- It adds orchestration complexity (analysis fan-out, on-disk handoff,
  generation scheduling) for a throughput gain the serial version does not need.
- The context-isolation win is already captured by the serial subagent design.

Implement it only if batch throughput becomes a real pain and the serial version
is demonstrably too slow.
