#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# Ported from the llm_wiki TypeScript source (src/lib/*.ts).
# Licensed under GPL-3.0-only; see LICENSE for details.
"""Broken-link fix-suggestion + related-page scoring.

Faithfully ports src/lib/lint.ts:
  - levenshtein / stringSimilarity  (lint.ts:91-125)
  - suggestBrokenTarget             (lint.ts:194-205)
  - suggestRelatedPage              (lint.ts:207-232)
  - normalizeLinkTarget             (lint.ts:57-63)
  - tokenizeForSuggestion           (lint.ts:78-89)

The TS source is ground truth. stringSimilarity (the broken-link scorer) applies
NO same-folder bonus — that bonus lives only in suggestRelatedPage.
"""
import argparse, json, math, re, unicodedata

BROKEN_LINK_SUGGESTION_MIN_SCORE = 0.74
RELATED_PAGE_SUGGESTION_MIN_SCORE = 0.08
SAME_FOLDER_SCORE_BONUS = 0.08
SINGLE_CJK_TOKEN_WEIGHT = 0.35
SUGGESTION_TOKEN_WINDOW = 4000
SAME_BASENAME_SCORE = 0.96
CONTAINS_TARGET_SCORE = 0.82

# CJK range U+3400–U+9FFF, matching lint.ts /[\\u3400-\\u9fff]/u
CJK_RE = re.compile(r"[㐀-鿿]")
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _normalize_link_target(target):
    """Port of normalizeLinkTarget (lint.ts:57-63):
    normalizePath (backslash -> forward slash), drop leading wiki/, drop .md,
    trim, lowercase. NOTE: no underscore->dash replacement (the old _norm did
    that and diverged from the TS)."""
    s = target.replace("\\", "/")
    s = re.sub(r"^wiki/", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\.md$", "", s, flags=re.IGNORECASE)
    return s.strip().lower()


def _get_file_name(p):
    """Port of getFileName (path-utils.ts:22-25): last segment after '/'."""
    parts = p.replace("\\", "/").split("/")
    return parts[-1] if parts else p


def levenshtein(a, b):
    """Standard DP edit distance. Port of lint.ts:91-110."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    previous = list(range(len(b) + 1))
    current = [0] * (len(b) + 1)
    for i in range(1, len(a) + 1):
        current[0] = i
        ai = a[i - 1]
        for j in range(1, len(b) + 1):
            cost = 0 if ai == b[j - 1] else 1
            current[j] = min(current[j - 1] + 1, previous[j] + 1, previous[j - 1] + cost)
        for j in range(len(b) + 1):
            previous[j] = current[j]
    return previous[len(b)]


def string_similarity(a, b):
    """Port of stringSimilarity (lint.ts:112-125). Returns a score in [0, 1]."""
    left = _normalize_link_target(a)
    right = _normalize_link_target(b)
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    left_base = _get_file_name(left)
    right_base = _get_file_name(right)
    if left_base == right_base:
        return SAME_BASENAME_SCORE
    if right in left or left in right:
        return CONTAINS_TARGET_SCORE
    if len(left_base) < 5 or len(right_base) < 5:
        return 0.0
    max_len = max(len(left_base), len(right_base))
    if max_len == 0:
        return 0.0
    return 1.0 - levenshtein(left_base, right_base) / max_len


def _similarity_with_reason(a, b):
    score = string_similarity(a, b)
    if score <= 0.0:
        return score, ""
    left = _normalize_link_target(a)
    right = _normalize_link_target(b)
    if left == right:
        return score, "exact match"
    if _get_file_name(left) == _get_file_name(right):
        return score, "same basename"
    if right in left or left in right:
        return score, "contains target"
    return score, "levenshtein similarity"


def score_broken_link(target, candidate):
    """Port of suggestBrokenTarget's per-candidate score (lint.ts:194-205):
    max over slug / shortName / title of stringSimilarity(target, field).
    No same-folder bonus (stringSimilarity has none). Score is bounded [0, 1]."""
    best_score = 0.0
    best_reason = ""
    for field in ("slug", "shortName", "title"):
        val = candidate.get(field, "")
        if not val:
            continue
        s, reason = _similarity_with_reason(target, val)
        if s > best_score:
            best_score = s
            best_reason = reason
    reasons = [best_reason] if best_reason else []
    return {"score": round(best_score, 4), "reasons": reasons}


def suggest_fixes(target, candidates, threshold=BROKEN_LINK_SUGGESTION_MIN_SCORE):
    out = []
    for c in candidates:
        r = score_broken_link(target, c)
        if r["score"] >= threshold:
            out.append({"slug": c.get("slug"), "shortName": c.get("shortName"),
                        "title": c.get("title"), "path": c.get("path"),
                        "score": r["score"], "reasons": r["reasons"]})
    out.sort(key=lambda x: -x["score"])
    return out


def _tokenize_for_suggestion(text):
    """Port of tokenizeForSuggestion (lint.ts:78-89): NFKC + lowercase, keep
    [\\p{L}\\p{N}]+ runs of length >= 2, and for any token containing CJK also
    add each individual character."""
    tokens = set()
    normalized = unicodedata.normalize("NFKC", text).lower()
    for m in _WORD_RE.finditer(normalized):
        token = m.group(0)
        if len(token) >= 2:
            tokens.add(token)
        if CJK_RE.search(token):
            for ch in token:
                tokens.add(ch)
    return tokens


def score_related(node_text, candidate_text, threshold=RELATED_PAGE_SUGGESTION_MIN_SCORE,
                  node_folder="", candidate_folder=""):
    """Port of suggestRelatedPage's per-pair score (lint.ts:220-229):
    cosine overlap / sqrt(|a|*|b|) over token sets + same-folder bonus.
    Returns the raw score (the `threshold` default uses RELATED_PAGE_SUGGESTION_MIN_SCORE)."""
    a = _tokenize_for_suggestion(node_text)
    b = _tokenize_for_suggestion(candidate_text)
    if not a or not b:
        return 0.0
    overlap = 0.0
    for tok in a:
        if tok in b:
            overlap += SINGLE_CJK_TOKEN_WEIGHT if (len(tok) == 1 and CJK_RE.search(tok)) else 1.0
    if overlap == 0:
        return 0.0
    folder_bonus = SAME_FOLDER_SCORE_BONUS if (node_folder and node_folder == candidate_folder) else 0.0
    return overlap / math.sqrt(max(1, len(a)) * max(1, len(b))) + folder_bonus


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", required=True)
    p.add_argument("--candidates-file", required=True)
    a = p.parse_args()
    cands = json.load(open(a.candidates_file, encoding="utf-8"))
    print(json.dumps(suggest_fixes(a.target, cands)))

if __name__ == "__main__":
    main()
