#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# Ported from the llm_wiki TypeScript source (src/lib/*.ts).
# Licensed under GPL-3.0-only; see LICENSE for details.
"""4-signal graph relevance. Ports src/lib/graph-relevance.ts::calculateRelevance."""
import argparse, json, math

WEIGHTS = {"directLink": 3.0, "sourceOverlap": 4.0, "commonNeighbor": 1.5, "typeAffinity": 1.0}

TYPE_AFFINITY = {
    "entity":    {"concept": 1.2, "entity": 0.8, "source": 1.0, "synthesis": 1.0, "query": 0.8},
    "concept":   {"entity": 1.2, "concept": 0.8, "source": 1.0, "synthesis": 1.2, "query": 1.0},
    "source":    {"entity": 1.0, "concept": 1.0, "source": 0.5, "query": 0.8, "synthesis": 1.0},
    "query":     {"concept": 1.0, "entity": 0.8, "synthesis": 1.0, "source": 0.8, "query": 0.5},
    "synthesis": {"concept": 1.2, "entity": 1.0, "source": 1.0, "query": 1.0, "synthesis": 0.8},
}


def _neighbors(node):
    return set(node.get("outLinks", [])) | set(node.get("inLinks", []))


def _degree(node):
    return len(node.get("outLinks", [])) + len(node.get("inLinks", []))


def calculate_relevance(a, b, graph):
    if a["id"] == b["id"]:
        return 0.0
    # direct link
    fwd = 1 if b["id"] in a.get("outLinks", []) else 0
    bwd = 1 if a["id"] in b.get("outLinks", []) else 0
    direct = (fwd + bwd) * WEIGHTS["directLink"]
    # source overlap
    sa = set(a.get("sources", []))
    shared = sum(1 for s in b.get("sources", []) if s in sa)
    source_overlap = shared * WEIGHTS["sourceOverlap"]
    # adamic-adar
    na, nb = _neighbors(a), _neighbors(b)
    node_map = {n["id"]: n for n in graph["nodes"]}
    aa = 0.0
    for nid in na & nb:
        n = node_map.get(nid)
        if n:
            aa += 1.0 / math.log(max(_degree(n), 2))
    common = aa * WEIGHTS["commonNeighbor"]
    # type affinity
    aff = TYPE_AFFINITY.get(a.get("type", ""), {}).get(b.get("type", ""), 0.5)
    type_aff = aff * WEIGHTS["typeAffinity"]
    return direct + source_overlap + common + type_aff


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--graph-file", required=True)
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    a = p.parse_args()
    graph = json.load(open(a.graph_file, encoding="utf-8"))
    node_map = {n["id"]: n for n in graph["nodes"]}
    print(json.dumps({"score": calculate_relevance(node_map[a.a], node_map[a.b], graph)}))

if __name__ == "__main__":
    main()
