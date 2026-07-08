#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# Ported from the llm_wiki TypeScript source (src/lib/*.ts).
# Licensed under GPL-3.0-only; see LICENSE for details.
"""Long-source ingest chunk planner.

Faithfully ports the dynamic source-budget and chunk-sizing logic from
src/lib/ingest.ts:
  - computeIngestSourceBudget  (ingest.ts:2108-2118, context-budget.ts:54-99)
  - the chunking decision       (ingest.ts:769-775)
  - targetChars / overlapChars  (ingest.ts:2424-2425)

The single-pass threshold is the DYNAMIC sourceBudget (not a fixed 300000).
"""
import argparse, json, math

LONG_SOURCE_MIN_BUDGET = 8_000
LONG_SOURCE_MAX_SINGLE_PASS_BUDGET = 300_000
LONG_SOURCE_CHUNK_MIN = 12_000
LONG_SOURCE_CHUNK_MAX = 60_000
LONG_SOURCE_DIGEST_MAX = 15_000
LONG_SOURCE_CHUNK_ANALYSIS_MAX = 40_000

# Overlap clamp bounds (ingest.ts:2425: clampNumber(..., 800, 3_000))
OVERLAP_MIN = 800
OVERLAP_MAX = 3_000

# Context-budget defaults (context-budget.ts:54-58)
DEFAULT_MAX_CTX = 204_800
RESPONSE_RESERVE_FRAC = 0.15
# A sensible default for the stable prompt context (schema+purpose+index+overview).
# Matches the stableReserve floor of 12_000 in ingest.ts:2113.
DEFAULT_STABLE_CONTEXT_LENGTH = 12_000


def _clamp(value, lo, hi):
    return max(lo, min(hi, value))


def compute_ingest_source_budget(max_ctx, stable_context_length):
    """Port of computeIngestSourceBudget (ingest.ts:2108-2118).

    `max_ctx` falsy/<=0 falls back to DEFAULT_MAX_CTX (context-budget.ts:70-73).
    """
    max_ctx = max_ctx if (max_ctx and max_ctx > 0) else DEFAULT_MAX_CTX
    response_reserve = math.floor(max_ctx * RESPONSE_RESERVE_FRAC)
    stable_reserve = min(math.floor(max_ctx * 0.25), max(12_000, stable_context_length))
    instruction_reserve = max(12_000, math.floor(max_ctx * 0.08))
    available = max_ctx - response_reserve - stable_reserve - instruction_reserve
    upper = min(
        LONG_SOURCE_MAX_SINGLE_PASS_BUDGET,
        max(LONG_SOURCE_MIN_BUDGET, math.floor(max_ctx * 0.6)),
    )
    return _clamp(math.floor(available), LONG_SOURCE_MIN_BUDGET, upper)


def _layout_chunks(total_chars, target_chars, overlap_chars):
    """Lay out chunks of `target_chars` with `overlap_chars` overlap between
    adjacent chunks. Contiguous coverage is preserved: chunks[0].charStart == 0,
    last.charEnd == total_chars, no gaps (overlaps allowed), and no chunk is
    smaller than LONG_SOURCE_CHUNK_MIN."""
    advance = target_chars - overlap_chars
    if advance < 1:
        advance = 1
    chunks = []
    pos = 0
    idx = 0
    while pos + target_chars < total_chars:
        chunks.append({"index": idx, "charStart": pos, "charEnd": pos + target_chars})
        pos += advance
        idx += 1
    if not chunks:
        return [{"index": 0, "charStart": 0, "charEnd": total_chars}]
    tail_size = total_chars - pos
    if tail_size < LONG_SOURCE_CHUNK_MIN:
        # Sub-min trailing sliver: pull the final chunk back so it has full
        # target size and ends at total (no gap, no sliver). Fall back to
        # absorbing the sliver into the previous chunk if pulling back would
        # invert chunk order (tail smaller than the overlap).
        start = max(0, total_chars - target_chars)
        if start >= chunks[-1]["charStart"]:
            chunks.append({"index": idx, "charStart": start, "charEnd": total_chars})
        else:
            chunks[-1]["charEnd"] = total_chars
    else:
        chunks.append({"index": idx, "charStart": pos, "charEnd": total_chars})
    for i, c in enumerate(chunks):
        c["index"] = i
    return chunks


def plan_long_source(total_chars, max_ctx=DEFAULT_MAX_CTX,
                     stable_context_length=DEFAULT_STABLE_CONTEXT_LENGTH):
    """Plan how a source of `total_chars` is analyzed.

    The single-pass threshold is the dynamic `sourceBudget` returned by
    `compute_ingest_source_budget` (ingest.ts:770-775), NOT a fixed 300000.
    When chunked, targetChars = clamp(floor(sourceBudget*0.55), 12000, 60000)
    and overlapChars = clamp(floor(targetChars*0.08), 800, 3000) (ingest.ts:2424-2425)."""
    source_budget = compute_ingest_source_budget(max_ctx, stable_context_length)
    if total_chars <= source_budget:
        return {
            "needsChunking": False,
            "singlePass": True,
            "analysisCap": min(total_chars, LONG_SOURCE_CHUNK_ANALYSIS_MAX),
            "digestBudget": min(LONG_SOURCE_DIGEST_MAX, total_chars),
            "sourceBudget": source_budget,
            "chunks": [{"index": 0, "charStart": 0, "charEnd": total_chars}],
        }
    target_chars = _clamp(math.floor(source_budget * 0.55), LONG_SOURCE_CHUNK_MIN, LONG_SOURCE_CHUNK_MAX)
    overlap_chars = _clamp(math.floor(target_chars * 0.08), OVERLAP_MIN, OVERLAP_MAX)
    chunks = _layout_chunks(total_chars, target_chars, overlap_chars)
    return {
        "needsChunking": True,
        "singlePass": False,
        "analysisCap": LONG_SOURCE_CHUNK_ANALYSIS_MAX,
        "digestBudget": LONG_SOURCE_DIGEST_MAX,
        "sourceBudget": source_budget,
        "targetChars": target_chars,
        "overlapChars": overlap_chars,
        "chunks": chunks,
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--chars", type=int, required=True)
    p.add_argument("--max-ctx", type=int, default=None,
                   help="LLM max context size (default 204800)")
    p.add_argument("--stable-context-length", type=int, default=None,
                   help="stable prompt context length: schema+purpose+index+overview (default 12000)")
    a = p.parse_args()
    max_ctx = a.max_ctx if a.max_ctx is not None else DEFAULT_MAX_CTX
    stable = a.stable_context_length if a.stable_context_length is not None else DEFAULT_STABLE_CONTEXT_LENGTH
    print(json.dumps(plan_long_source(a.chars, max_ctx, stable)))


if __name__ == "__main__":
    main()
