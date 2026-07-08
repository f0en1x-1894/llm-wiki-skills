#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# Ported from the llm_wiki TypeScript source (src/lib/*.ts).
# Licensed under GPL-3.0-only; see LICENSE for details.
"""Tokenized search + RRF hybrid merge. Ports src/lib/search.ts."""
import argparse, json, re

STOP_WORDS = {
    "的","是","了","什么","在","有","和","与","对","从",
    "the","is","a","an","what","how","are","was","were",
    "do","does","did","be","been","being","have","has","had",
    "it","its","in","on","at","to","for","of","with","by",
    "this","that","these","those",
}
SPLIT_RE = re.compile(r'''[\s,，。！？、；：""''（）()\-_/\\·~～…]+''')
CJK_RE = re.compile(r"[一-鿿㐀-䶿]")


def tokenize_query(query):
    raw = [t for t in SPLIT_RE.split(query.lower()) if len(t) > 1 and t not in STOP_WORDS]
    tokens = []
    for tok in raw:
        if CJK_RE.search(tok) and len(tok) > 2:
            chars = list(tok)
            for i in range(len(chars) - 1):
                tokens.append(chars[i] + chars[i + 1])
            for ch in chars:
                if ch not in STOP_WORDS:
                    tokens.append(ch)
            tokens.append(tok)
        else:
            tokens.append(tok)
    seen, out = set(), []
    for t in tokens:
        if t not in seen:
            seen.add(t); out.append(t)
    return out


def rrf_merge(keyword_results, vector_results, k=60):
    scores, flags = {}, {}
    for rank, r in enumerate(keyword_results):
        p = r["path"]
        scores[p] = scores.get(p, 0.0) + 1.0 / (k + rank)
        flags.setdefault(p, {"tokenHits": False, "vectorHits": False})
        flags[p]["tokenHits"] = True
    for rank, r in enumerate(vector_results):
        p = r["path"]
        scores[p] = scores.get(p, 0.0) + 1.0 / (k + rank)
        flags.setdefault(p, {"tokenHits": False, "vectorHits": False})
        flags[p]["vectorHits"] = True
    merged = [{"path": p, "score": round(s, 6),
               "tokenHits": flags[p]["tokenHits"], "vectorHits": flags[p]["vectorHits"]}
              for p, s in scores.items()]
    merged.sort(key=lambda x: -x["score"])
    return merged


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tokenize"); t.add_argument("--query", required=True)
    m = sub.add_parser("merge")
    m.add_argument("--keyword-file", required=True); m.add_argument("--vector-file", required=True)
    a = p.parse_args()
    if a.cmd == "tokenize":
        print(json.dumps({"tokens": tokenize_query(a.query)}))
    else:
        kw = json.load(open(a.keyword_file, encoding="utf-8"))
        vec = json.load(open(a.vector_file, encoding="utf-8"))
        print(json.dumps(rrf_merge(kw, vec)))

if __name__ == "__main__":
    main()
