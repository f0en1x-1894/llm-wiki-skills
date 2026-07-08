# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# This file tests a Python port of the llm_wiki TypeScript source.
# Licensed under GPL-3.0-only; see LICENSE for details.
# test_search_hybrid.py
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from search_hybrid import tokenize_query, rrf_merge

def test_stopword_removed():
    toks = tokenize_query("the GPT model")
    assert "the" not in toks
    assert "gpt" in toks

def test_cjk_bigram():
    toks = tokenize_query("注意力机制")  # 5 chars, >2 -> bigrams
    assert "注意" in toks
    assert "力机" in toks
    assert "注意力机制" in toks

def test_single_cjk_token_kept():
    toks = tokenize_query("猫狗")  # length 2, not >2 -> kept whole
    assert "猫狗" in toks

def test_rrf_merge_boosts_both():
    kw = [{"path":"a.md","score":10.0},{"path":"b.md","score":5.0}]
    vec = [{"path":"a.md","score":0.9},{"path":"c.md","score":0.8}]
    merged = rrf_merge(kw, vec)
    # a.md appears in both -> highest
    assert merged[0]["path"] == "a.md"
    assert merged[0]["tokenHits"] is True and merged[0]["vectorHits"] is True
    paths = [m["path"] for m in merged]
    assert set(paths) == {"a.md","b.md","c.md"}


def test_ascii_quote_separators():
    # upstream uses ASCII " (0x22) and ' (0x27) as separators -- src/lib/search.ts:40.
    # byte-verified: app regex char class is 22 22 27 27, NOT CJK curly quotes.
    toks = tokenize_query('注意"力"机制')
    assert '注意' in toks
    assert '力' not in toks  # single-char len 1, filtered out
    assert '机制' in toks
