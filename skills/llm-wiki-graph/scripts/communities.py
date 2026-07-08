#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# Ported from the llm_wiki TypeScript source (src/lib/*.ts).
# Licensed under GPL-3.0-only; see LICENSE for details.
"""Louvain community detection + cohesion. Uses networkx."""
import argparse, json
import networkx as nx

PALETTE = ["#5B8FF9","#5AD8A6","#5D7092","#F6BD16","#E86452","#6DC8EC",
           "#945FB9","#FF9845","#1E9493","#FF99C3","#94694F","#5E6D2C"]
SPARSE_THRESHOLD = 0.15
SPARSE_MIN_SIZE = 3


def detect_communities(nodes, edges):
    g = nx.Graph()
    for n in nodes:
        g.add_node(n["id"])
    node_ids = set(g.nodes())
    for e in edges:
        # Guard like src/lib/wiki-graph.ts:43-50 — only add edges whose both
        # endpoints are declared nodes, so an edge referencing an unknown node
        # never auto-creates a phantom node.
        s, t = e["source"], e["target"]
        if s in node_ids and t in node_ids:
            g.add_edge(s, t, weight=e.get("weight", 1.0))
    comms = nx.community.louvain_communities(g, weight="weight", seed=42)
    assignment, out = {}, []
    for cid, members in enumerate(comms):
        member_set = set(members)
        for m in members:
            assignment[m] = cid
        k = len(members)
        internal = sum(1 for u, v in g.edges() if u in member_set and v in member_set)
        possible = k * (k - 1) / 2 if k > 1 else 0
        cohesion = (internal / possible) if possible > 0 else 0.0
        out.append({
            "id": cid, "members": sorted(members),
            "cohesion": round(cohesion, 4),
            "sparse": cohesion < SPARSE_THRESHOLD and k >= SPARSE_MIN_SIZE,
            "paletteIndex": cid % 12,
        })
    out.sort(key=lambda c: -len(c["members"]))
    return {"communities": out, "assignment": assignment, "palette": PALETTE}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--graph-file", required=True)
    a = p.parse_args()
    g = json.load(open(a.graph_file, encoding="utf-8"))
    print(json.dumps(detect_communities(g["nodes"], g["edges"])))

if __name__ == "__main__":
    main()
