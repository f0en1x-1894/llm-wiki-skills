# Long-Source Chunking

The reference for how `llm-wiki-ingest` handles sources too large for a single
LLM pass. `SKILL.md` names the chunk planner; this file defines the
`LONG_SOURCE_*` constants, the **dynamic** source budget, the no-chunk /
single-pass / chunked decision tree, the per-chunk analysis cap, the digest
budget, the chunk-sizing formulas, and the exact CLI. The script
`llm-wiki-ingest/scripts/chunk_source.py` is the source of truth — its
constants and `plan_long_source` / `compute_ingest_source_budget` logic are
authoritative; the prose here mirrors them exactly. The planner ports
`computeIngestSourceBudget` (ingest.ts:2108-2118) and the chunking decision
(ingest.ts:769-775) and sizing (ingest.ts:2424-2425).

## Why Chunk

A single LLM pass over an over-budget source either truncates (losing the tail)
or dilutes attention across too much text (producing shallow analysis). The
chunk planner avoids both by deciding, from the source's character count and the
model's context window, whether to chunk, how many chunks to make, and how large
each may be. The decision is purely numeric and requires no LLM call — it runs
before Step 1 and shapes how the analysis pass is invoked.

## Constants

All budgets are in **characters**, not tokens, so they are computable without an
LLM call and consistent with the cache hash and review thresholds.

| Constant | Value | Meaning |
|----------|-------|---------|
| `LONG_SOURCE_MIN_BUDGET` | 8,000 | Floor for the source budget (and the lower clamp bound). |
| `LONG_SOURCE_MAX_SINGLE_PASS_BUDGET` | 300,000 | Ceiling for the source budget's upper bound. |
| `LONG_SOURCE_CHUNK_MIN` | 12,000 | Floor for each chunk's size. No chunk is smaller than this. |
| `LONG_SOURCE_CHUNK_MAX` | 60,000 | Ceiling for each chunk's size and the target-chars clamp upper bound. |
| `LONG_SOURCE_DIGEST_MAX` | 15,000 | Budget for the digest pass that merges per-chunk analyses into one analysis JSON before generation. |
| `LONG_SOURCE_CHUNK_ANALYSIS_MAX` | 40,000 | Per-chunk analysis cap: each chunk's analysis output is bounded so the digest stays manageable. |
| `OVERLAP_MIN` / `OVERLAP_MAX` | 800 / 3,000 | Clamp bounds for the inter-chunk overlap. |
| `DEFAULT_MAX_CTX` | 204,800 | Fallback model context size when none is supplied (context-budget.ts:54). |
| `DEFAULT_STABLE_CONTEXT_LENGTH` | 12,000 | Default stable prompt context (schema+purpose+index+overview), matching the stableReserve floor. |

## Dynamic Source Budget

The single-pass threshold is **not** a fixed 300,000. It is the dynamic
`sourceBudget` returned by `compute_ingest_source_budget(max_ctx,
stable_context_length)` (ingest.ts:2108-2118), which scales with the model's
context window:

```
maxCtx            = max_ctx if max_ctx > 0 else 204_800            (context-budget.ts:70-73)
responseReserve   = floor(maxCtx * 0.15)                           (context-budget.ts:75)
stableReserve     = min(floor(maxCtx * 0.25), max(12_000, stable_context_length))
instructionReserve= max(12_000, floor(maxCtx * 0.08))
available         = maxCtx - responseReserve - stableReserve - instructionReserve
upper             = min(300_000, max(8_000, floor(maxCtx * 0.6)))
sourceBudget      = clamp(floor(available), 8_000, upper)
```

Worked values (default `stable_context_length = 12_000`):

- `maxCtx = 204_800` (default) → `responseReserve = 30_720`, `stableReserve = 12_000`,
  `instructionReserve = 16_384`, `available = 145_696`, `upper = 122_880` →
  **`sourceBudget = 122_880`**.
- `maxCtx = 512_000` → `available = 382_240`, `upper = 300_000` →
  **`sourceBudget = 300_000`** (clamped to the cap).

Because the budget scales with `maxCtx`, a source that chunks under a small
context window may be single-pass under a large one.

## Decision Tree

Given `total_chars` (the parsed source's character count), `plan_long_source`
returns a plan with `needsChunking`, `singlePass`, `analysisCap`,
`digestBudget`, `sourceBudget`, and `chunks[]`. Two branches:

### 1. Single pass — `total_chars <= sourceBudget`

```json
{
  "needsChunking": false,
  "singlePass": true,
  "analysisCap": min(total_chars, 40000),
  "digestBudget": min(15000, total_chars),
  "sourceBudget": <budget>,
  "chunks": [{ "index": 0, "charStart": 0, "charEnd": <total_chars> }]
}
```

The source fits in one pass. The analysis output is capped at 40,000 characters
so the analysis JSON does not balloon. `digestBudget` is clamped to the source
size so trivially small sources do not reserve a 15K digest budget. One chunk
covers the whole source; no digest merge is needed. (There is no longer a
separate `<= 8_000` branch — the 8,000 floor is the lower clamp on
`sourceBudget`, and the `analysisCap = min(total, 40000)` formula already yields
`total` for sources below 40,000.)

### 2. Chunked — `total_chars > sourceBudget`

```json
{
  "needsChunking": true,
  "singlePass": false,
  "analysisCap": 40000,
  "digestBudget": 15000,
  "sourceBudget": <budget>,
  "targetChars": <target>,
  "overlapChars": <overlap>,
  "chunks": [
    { "index": 0, "charStart": 0,      "charEnd": 60000 },
    { "index": 1, "charStart": 57000,  "charEnd": 117000 },
    ...
  ]
}
```

## Chunk Sizing and Overlap

When chunked, the per-chunk target size and overlap are derived from the source
budget (ingest.ts:2424-2425):

```
targetChars = clamp(floor(sourceBudget * 0.55), 12_000, 60_000)
overlapChars = clamp(floor(targetChars * 0.08), 800, 3_000)
```

For the default `sourceBudget = 122_880`: `targetChars = clamp(67_584, …) = 60_000`
(capped at `CHUNK_MAX`) and `overlapChars = clamp(4_800, 800, 3_000) = 3_000`.

Chunks are laid out with `advance = targetChars - overlapChars` between adjacent
chunk starts. This gives **contiguous coverage with overlap** — every character
of the source belongs to at least one chunk, and adjacent chunks share an
`overlapChars`-wide window so a claim split across a boundary is not lost:

- `chunks[0].charStart == 0`
- `chunks[-1].charEnd == total_chars`
- `chunks[i+1].charStart == chunks[i].charEnd - overlapChars` (overlap, no gap)
- every chunk's size is in `[CHUNK_MIN, CHUNK_MAX]`

If the natural tail chunk would be smaller than `CHUNK_MIN` (a sub-min sliver),
the final chunk is pulled back so it has full `targetChars` size and ends at
`total_chars` (preserving coverage and the no-sliver invariant). Each chunk is
analyzed separately with its analysis output capped at `analysisCap` (40,000);
the per-chunk analyses are then merged in a digest pass bounded by
`digestBudget` (15,000) into a single analysis JSON that the generation pass
consumes.

The practical effect: a 2,000,000-character book under the default budget
produces ~34 chunks of ≤60K, each analyzed within 40K, digested into one ≤15K
analysis, which then drives page generation. The generation pass never sees the
raw 2M characters, and the analysis never truncates a chunk.

## Chunk Boundaries and Content Awareness

The planner computes boundaries purely by character count — it does not parse
sentence or paragraph structure. This is deliberate: the planner is a fast,
deterministic pre-pass with no LLM cost. The `overlapChars` window is the
planner's structural guarantee that a boundary does not silently drop a claim;
the upstream llm_wiki's `splitSourceIntoSemanticChunks` (ingest.ts:2214) additionally attaches
an `overlapBefore` text suffix when it actually invokes the LLM per chunk. The
`charStart` / `charEnd` values record the exact slice each chunk owns; the
overlap window is shared with the neighbor, not extra content.

## CLI

```
python llm-wiki-ingest/scripts/chunk_source.py --chars <integer> \
  [--max-ctx <integer>] [--stable-context-length <integer>]
```

- `--chars` (required) — the parsed source's total character count.
- `--max-ctx` (optional, default 204800) — the model's max context size.
- `--stable-context-length` (optional, default 12000) — the stable prompt
  context length (schema + purpose + index + overview).

The script prints the plan JSON (the shapes shown above) on stdout and exits 0.

Run this before Step 1 whenever a source is suspected to exceed the single-pass
budget. The plan's `needsChunking` flag is the signal: if `false`, proceed with
a single analysis pass (respecting `analysisCap`); if `true`, loop over
`chunks[]`, analyze each within `analysisCap`, then run the digest pass within
`digestBudget` before generation. Chunks are analyzed **in sequence** (never
parallel — the serial queue forbids concurrent LLM calls), and the digest runs
once after all chunk analyses complete.
