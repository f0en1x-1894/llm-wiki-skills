# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# This file tests a Python port of the llm_wiki TypeScript source.
# Licensed under GPL-3.0-only; see LICENSE for details.
# test_lint_score.py
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from lint_score import score_broken_link, suggest_fixes, score_related, string_similarity

def test_exact_match():
    # normalized target equals normalized slug -> 1.0 (stringSimilarity: left === right)
    r = score_broken_link("kv-cache", {"slug":"kv-cache","title":"KV Cache"})
    assert abs(r["score"] - 1.0) < 1e-9

def test_same_basename():
    # basenames match but full paths differ -> 0.96 (SAME_BASENAME_SCORE)
    r = score_broken_link("concepts/kv-cache", {"slug":"entities/kv-cache","title":"KV Cache"})
    assert abs(r["score"] - 0.96) < 1e-9
    assert r["reasons"] == ["same basename"]

def test_short_name_field_considered():
    # slug/title don't match, but shortName matches basename -> 0.96
    r = score_broken_link("concepts/kv-cache", {"slug":"other","shortName":"entities/kv-cache","title":"Other"})
    assert abs(r["score"] - 0.96) < 1e-9

def test_contains_target():
    r = score_broken_link("attention", {"slug":"attention-mechanism","title":"Attention Mechanism"})
    assert abs(r["score"] - 0.82) < 1e-9
    assert r["reasons"] == ["contains target"]

def test_levenshtein_fallback():
    # close-but-not-equal basenames, not contained, both >= 5 chars -> Levenshtein
    r = score_broken_link("kitten", {"slug":"sitting","title":"Sitting"})
    # levenshtein("kitten","sitting") = 3, maxLen = 7 -> 1 - 3/7 ~ 0.5714 (rounded to 4dp)
    assert 0.0 < r["score"] < 1.0
    assert abs(r["score"] - round(1 - 3/7, 4)) < 1e-9
    assert r["reasons"] == ["levenshtein similarity"]

def test_short_base_guard():
    # basenames shorter than 5 chars, no exact/contains match -> 0
    r = score_broken_link("ab", {"slug":"cd","title":"Cd"})
    assert r["score"] == 0.0

def test_score_capped_at_one():
    # exact match with matching folder must stay 1.0, never 1.08 (old Jaccard+bonus bug)
    r = score_broken_link("kv-cache", {"slug":"kv-cache","title":"KV Cache","folder":"concepts","targetFolder":"concepts"})
    assert abs(r["score"] - 1.0) < 1e-9
    assert r["score"] <= 1.0

def test_string_similarity_bounded():
    # the primitive itself never exceeds 1.0
    for a, b in [("kv-cache","kv-cache"), ("a","b"), ("transformer","transformers")]:
        assert string_similarity(a, b) <= 1.0

def test_suggest_filters_threshold():
    cands = [{"slug":"kv-cache","title":"KV Cache","folder":"concepts"},
             {"slug":"other","title":"Other","folder":"entities"}]
    s = suggest_fixes("kv-cache", cands)
    assert len(s) == 1 and s[0]["slug"] == "kv-cache"
    # shortName is now part of the suggestion shape
    assert "shortName" in s[0]

def test_single_cjk_contains():
    # single CJK char target contained in a CJK slug -> contains tier (0.82)
    r = score_broken_link("猫", {"slug":"猫狗","title":"猫狗","folder":"concepts"})
    assert abs(r["score"] - 0.82) < 1e-9

def test_score_related_above_threshold():
    a = "transformer architecture attention mechanism"
    b = "transformer attention mechanism details"
    score = score_related(a, b)
    assert score >= 0.08  # RELATED_PAGE_SUGGESTION_MIN_SCORE

def test_score_related_below_threshold():
    a = "transformer architecture"
    b = "kitchen recipe cooking"
    score = score_related(a, b)
    assert score < 0.08

def test_score_related_folder_bonus():
    a = "transformer attention"
    b = "transformer details"
    base = score_related(a, b)
    with_bonus = score_related(a, b, node_folder="concepts", candidate_folder="concepts")
    assert abs(with_bonus - (base + 0.08)) < 1e-9
