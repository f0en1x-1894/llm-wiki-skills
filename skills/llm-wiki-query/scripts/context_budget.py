#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# Ported from the llm_wiki TypeScript source (src/lib/*.ts).
# Licensed under GPL-3.0-only; see LICENSE for details.
"""Context-budget allocator for chat context assembly.

Ports src/lib/context-budget.ts verbatim. Given an LLM's maxContextSize
(in characters), compute per-section character budgets. Prints JSON.
"""
import argparse, json, math

DEFAULT_MAX_CTX = 204_800
RESPONSE_RESERVE_FRAC = 0.15
INDEX_BUDGET_FRAC = 0.05
PAGE_BUDGET_FRAC = 0.5
PER_PAGE_FRAC = 0.3
PER_PAGE_FLOOR = 5_000


def compute_context_budget(max_context_size):
    if isinstance(max_context_size, (int, float)) and max_context_size > 0:
        max_ctx = max_context_size
    else:
        max_ctx = DEFAULT_MAX_CTX
    response_reserve = math.floor(max_ctx * RESPONSE_RESERVE_FRAC)
    index_budget = math.floor(max_ctx * INDEX_BUDGET_FRAC)
    page_budget = math.floor(max_ctx * PAGE_BUDGET_FRAC)
    max_page_size = min(
        page_budget,
        max(PER_PAGE_FLOOR, math.floor(page_budget * PER_PAGE_FRAC)),
    )
    return {
        "maxCtx": max_ctx,
        "responseReserve": response_reserve,
        "indexBudget": index_budget,
        "pageBudget": page_budget,
        "maxPageSize": max_page_size,
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--max-ctx", type=int, default=None)
    args = p.parse_args()
    print(json.dumps(compute_context_budget(args.max_ctx)))


if __name__ == "__main__":
    main()
