# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# This file tests a Python port of the llm_wiki TypeScript source.
# Licensed under GPL-3.0-only; see LICENSE for details.
# test_communities.py
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from communities import detect_communities

def test_two_dense_clusters():
    # cluster A: a1-a2-a3 fully connected ; cluster B: b1-b2-b3 fully connected ; one bridge a1-b1
    nodes = [{"id": x} for x in ["a1","a2","a3","b1","b2","b3"]]
    edges = []
    for u, v in [("a1","a2"),("a1","a3"),("a2","a3"),("b1","b2"),("b1","b3"),("b2","b3"),("a1","b1")]:
        edges.append({"source": u, "target": v, "weight": 3.0})
    r = detect_communities(nodes, edges)
    assert len(r["communities"]) == 2
    # each cluster of 3 fully connected: 3 internal edges, possible 3 -> cohesion 1.0
    for c in r["communities"]:
        if len(c["members"]) == 3:
            assert abs(c["cohesion"] - 1.0) < 1e-9
            assert c["sparse"] is False

def test_sparse_flag():
    # 4 nodes, only 2 edges (a-b, c-d) -> one community, low internal density
    nodes = [{"id": x} for x in ["a", "b", "c", "d"]]
    edges = [{"source": "a", "target": "b", "weight": 3.0},
             {"source": "c", "target": "d", "weight": 3.0}]
    r = detect_communities(nodes, edges)
    # Louvain on this graph may split into 2 communities (a-b / c-d) or keep 1.
    # Either way: a 2-node fully-connected community has cohesion 1.0 (not sparse);
    # a 4-node community with 2 edges has cohesion 2/6 = 0.33 (not sparse either).
    for c in r["communities"]:
        assert c["cohesion"] <= 1.0
        if len(c["members"]) >= 3:
            # 4 nodes, 2 internal edges -> 2/6 ~ 0.33, above the 0.15 sparse threshold
            assert c["sparse"] is False

def test_palette_index():
    nodes = [{"id": str(i)} for i in range(6)]
    edges = [{"source": str(i), "target": str((i+1)%6), "weight": 3.0} for i in range(6)]
    r = detect_communities(nodes, edges)
    assert "palette" in r and len(r["palette"]) == 12

def test_edge_with_unknown_node_dropped():
    # An edge referencing a node not in the declared nodes list must be dropped
    # (no phantom node created), matching src/lib/wiki-graph.ts:43-50.
    nodes = [{"id": "a"}, {"id": "b"}]
    edges = [{"source": "a", "target": "b", "weight": 3.0},
             {"source": "a", "target": "phantom", "weight": 3.0}]
    r = detect_communities(nodes, edges)
    assigned = set(r["assignment"].keys())
    assert assigned == {"a", "b"}          # phantom never materialized
    assert "phantom" not in assigned
    # community membership count is unaffected by the dangling edge
    total_members = sum(len(c["members"]) for c in r["communities"])
    assert total_members == 2
