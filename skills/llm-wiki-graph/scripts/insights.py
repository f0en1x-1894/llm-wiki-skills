#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# Ported from the llm_wiki TypeScript source (src/lib/*.ts).
# Licensed under GPL-3.0-only; see LICENSE for details.
"""Graph insights: surprising connections + knowledge gaps. Ports src/lib/graph-insights.ts."""
import argparse, json, sys

STRUCTURAL_IDS = {"index", "log", "overview"}
DISTANT_PAIRS = {"source-concept","concept-source","source-synthesis","synthesis-source",
                 "query-entity","entity-query"}
GAP_LIMIT = 8


def find_surprising(nodes, edges, limit=5):
    deg = {n["id"]: n.get("linkCount", 0) for n in nodes}
    max_deg = max(deg.values(), default=1) or 1
    node_map = {n["id"]: n for n in nodes}
    out = []
    for e in edges:
        s, t = node_map.get(e["source"]), node_map.get(e["target"])
        if not s or not t:
            continue
        if s["id"] in STRUCTURAL_IDS or t["id"] in STRUCTURAL_IDS:
            continue
        score, reasons = 0, []
        if s.get("community") != t.get("community"):
            score += 3; reasons.append("crosses community boundary")
        if s.get("type") != t.get("type"):
            pair = f"{s.get('type')}-{t.get('type')}"
            if pair in DISTANT_PAIRS:
                score += 2; reasons.append(f"connects {s.get('type')} to {t.get('type')}")
            else:
                score += 1; reasons.append("different types")
        ds, dt = deg[s["id"]], deg[t["id"]]
        if min(ds, dt) <= 2 and max(ds, dt) >= max_deg * 0.5:
            score += 2; reasons.append("peripheral node links to hub")
        w = e.get("weight", 0)
        if 0 < w < 2:
            score += 1; reasons.append("low-weight edge")
        if score >= 3:
            # Undirected, sorted key — matches graph-insights.ts:95
            # ([source.id, target.id].sort().join(":::")).
            key = ":::".join(sorted([s["id"], t["id"]]))
            out.append({"source": s["id"], "target": t["id"], "score": score,
                        "reasons": reasons, "key": key})
    out.sort(key=lambda x: -x["score"])
    return out[:limit]


def find_gaps(nodes, edges, communities, limit=GAP_LIMIT):
    """Port of detectKnowledgeGaps (src/lib/graph-insights.ts:114-193).

    Emits ONE aggregate isolated-node gap, sparse-community gaps, and up to 3
    bridge-node gaps (structural ids excluded, sorted by community-count desc).
    Total gaps are capped at `limit` (8 by default).
    """
    gaps = []
    node_map = {n["id"]: n for n in nodes}

    # 1. Isolated nodes (linkCount <= 1, exclude overview type + index/log ids).
    #    ONE aggregate gap listing every isolated id (graph-insights.ts:124-137).
    isolated = [
        n for n in nodes
        if n.get("linkCount", 0) <= 1
        and n.get("type") != "overview"
        and n["id"] not in ("index", "log")
    ]
    if isolated:
        top = isolated[:5]
        desc = ", ".join(n.get("label", n["id"]) for n in top)
        if len(isolated) > 5:
            desc += f" and {len(isolated) - 5} more"
        gaps.append({
            "type": "isolated-node",
            "title": f"{len(isolated)} isolated page{'s' if len(isolated) > 1 else ''}",
            "description": desc,
            "nodeIds": [n["id"] for n in isolated],
            "suggestion": "These pages have few or no connections. Consider adding [[wikilinks]] to related pages, or research to expand their content.",
        })

    # 2. Sparse communities (low cohesion) — graph-insights.ts:139-150.
    for c in communities:
        if c.get("sparse"):
            gaps.append({"type": "sparse-community", "title": f"community {c['id']}",
                         "nodeIds": c["members"], "suggestion": "Deep Research this sparse cluster"})

    # 3. Bridge nodes (neighbors span >= 3 communities), structural ids excluded,
    #    sorted by community-count desc, capped at 3 (graph-insights.ts:152-190).
    community_neighbors = {n["id"]: set() for n in nodes}
    for e in edges:
        s_node = node_map.get(e["source"])
        t_node = node_map.get(e["target"])
        if s_node and t_node:
            community_neighbors[e["source"]].add(t_node.get("community"))
            community_neighbors[e["target"]].add(s_node.get("community"))
    bridge_nodes = [
        n for n in nodes
        if n["id"] not in STRUCTURAL_IDS
        and len(community_neighbors.get(n["id"], set())) >= 3
    ]
    bridge_nodes.sort(
        key=lambda n: len(community_neighbors.get(n["id"], set())),
        reverse=True,
    )
    for bridge in bridge_nodes[:3]:
        comm_count = len(community_neighbors.get(bridge["id"], set()))
        gaps.append({
            "type": "bridge-node",
            "title": f"Key bridge: {bridge.get('label', bridge['id'])}",
            "description": f"Connects {comm_count} different knowledge clusters. This is a critical junction in your wiki.",
            "nodeIds": [bridge["id"]],
            "suggestion": "This page bridges multiple knowledge areas. Ensure it's well-maintained — if it's thin, expanding it will strengthen your entire wiki.",
        })

    return gaps[:limit]


def find_insights(nodes, edges, communities):
    return {"surprising": find_surprising(nodes, edges), "gaps": find_gaps(nodes, edges, communities)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--graph-file", required=True)
    a = p.parse_args()
    g = json.load(open(a.graph_file, encoding="utf-8"))
    sys.stdout.buffer.write(json.dumps(find_insights(g["nodes"], g["edges"], g["communities"]), ensure_ascii=False).encode("utf-8"))
    sys.stdout.buffer.write(b"\n")

if __name__ == "__main__":
    main()
