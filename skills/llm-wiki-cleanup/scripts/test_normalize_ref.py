# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# This file tests a Python port of the llm_wiki TypeScript source.
# Licensed under GPL-3.0-only; see LICENSE for details.
# test_normalize_ref.py
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from normalize_ref import (normalize_wiki_ref_key, build_deleted_keys,
                           clean_index_listing, strip_deleted_wikilinks)

def test_normalize_collapses_forms():
    assert normalize_wiki_ref_key("KV Cache") == "kvcache"
    assert normalize_wiki_ref_key("kv-cache") == "kvcache"
    assert normalize_wiki_ref_key("kv_cache") == "kvcache"
    assert normalize_wiki_ref_key("wiki/concepts/kv-cache.md") == "kvcache"

def test_punctuation_preserved():
    assert normalize_wiki_ref_key("Hello, World") == "hello,world"

def test_build_deleted_keys_both_forms():
    keys = set(build_deleted_keys([{"slug":"kv-cache","title":"KV Cache"}]))
    assert "kvcache" in keys

def test_index_listing_drops_deleted():
    text = "- [[KV Cache]] summary\n- [[Other]] keep\n"
    out = clean_index_listing(text, ["kvcache"])
    assert "[[KV Cache]]" not in out
    assert "[[Other]]" in out

def test_no_false_positive_substring():
    # deleting 'ai' must NOT strip [[OpenAI]]
    text = "- [[OpenAI]] x\n- [[AI Safety]] y\n"
    out = clean_index_listing(text, [normalize_wiki_ref_key("ai")])
    assert "[[OpenAI]]" in out
    assert "[[AI Safety]]" in out

def test_strip_wikilinks_uses_display():
    text = "see [[ai|the AI page]] and [[kept]]"
    out = strip_deleted_wikilinks(text, [normalize_wiki_ref_key("ai")])
    assert "the AI page" in out
    assert "[[kept]]" in out
