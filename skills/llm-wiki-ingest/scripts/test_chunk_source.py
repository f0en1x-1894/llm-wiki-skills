# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# This file tests a Python port of the llm_wiki TypeScript source.
# Licensed under GPL-3.0-only; see LICENSE for details.
# test_chunk_source.py
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from chunk_source import plan_long_source, compute_ingest_source_budget, DEFAULT_MAX_CTX

def test_short_source_no_chunking():
    p = plan_long_source(3000)
    assert p["needsChunking"] is False
    assert p["singlePass"] is True
    assert p["analysisCap"] == 3000
    assert len(p["chunks"]) == 1

def test_medium_single_pass():
    # default maxCtx=204800 -> sourceBudget=122880; 100000 <= 122880 -> single pass
    p = plan_long_source(100000)
    assert p["needsChunking"] is False
    assert p["singlePass"] is True
    assert p["analysisCap"] == 40000  # capped
    assert p["sourceBudget"] == 122880

def test_oversize_chunks():
    p = plan_long_source(500000)
    assert p["needsChunking"] is True
    assert p["singlePass"] is False
    assert p["digestBudget"] == 15000
    assert len(p["chunks"]) >= 9  # 500000/60000 ~ 8.3 -> 9
    # chunk sizes within [12000, 60000]
    for c in p["chunks"]:
        assert 12000 <= (c["charEnd"] - c["charStart"]) <= 60000
    # chunks cover the whole source contiguously
    assert p["chunks"][0]["charStart"] == 0
    assert p["chunks"][-1]["charEnd"] == 500000

def test_single_pass_digest_budget_capped_to_total():
    # total in (8000, 15000) -> digestBudget must not exceed total
    p = plan_long_source(10000)
    assert p["singlePass"] is True
    assert p["digestBudget"] == 10000

def test_compute_ingest_source_budget_default():
    # default maxCtx=204800, stable=12000 -> 122880 (clamped to the 0.6 upper bound)
    assert compute_ingest_source_budget(DEFAULT_MAX_CTX, 12000) == 122880

def test_compute_ingest_source_budget_large_ctx():
    # maxCtx=512000 -> upper=300000; available > upper -> clamped to 300000
    assert compute_ingest_source_budget(512000, 12000) == 300000

def test_dynamic_threshold_chunks():
    # 200000 source with default maxCtx: 200000 > sourceBudget(122880) -> chunked
    p = plan_long_source(200000)
    assert p["needsChunking"] is True
    assert p["sourceBudget"] == 122880
    assert 200000 > p["sourceBudget"]
    # targetChars = clamp(floor(122880*0.55), 12000, 60000) = 60000
    assert p["targetChars"] == 60000
    # overlapChars = clamp(floor(60000*0.08), 800, 3000) = 3000
    assert p["overlapChars"] == 3000

def test_large_max_ctx_single_pass():
    # 200000 source with max_ctx=512000 -> sourceBudget=300000 -> single pass
    p = plan_long_source(200000, max_ctx=512000)
    assert p["needsChunking"] is False
    assert p["singlePass"] is True
    assert p["sourceBudget"] == 300000

def test_chunk_overlap():
    # adjacent chunks overlap by overlapChars; coverage is contiguous (no gaps)
    p = plan_long_source(500000)
    assert p["needsChunking"] is True
    overlap = p["overlapChars"]
    chunks = p["chunks"]
    assert chunks[0]["charStart"] == 0
    assert chunks[-1]["charEnd"] == 500000
    for i in range(len(chunks) - 1):
        cur, nxt = chunks[i], chunks[i + 1]
        # no gap: next starts at or before current end
        assert nxt["charStart"] <= cur["charEnd"]
        # overlap equals overlapChars for the standard (non-tail) advance
        if nxt["charEnd"] - nxt["charStart"] == p["targetChars"]:
            assert cur["charEnd"] - nxt["charStart"] == overlap
