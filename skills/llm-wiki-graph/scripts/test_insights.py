# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# This file tests a Python port of the llm_wiki TypeScript source.
# Licensed under GPL-3.0-only; see LICENSE for details.
# test_insights.py
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from insights import find_insights

def test_cross_community_surprising():
    nodes = [
        {"id":"a","type":"entity","community":0,"linkCount":3},
        {"id":"b","type":"concept","community":1,"linkCount":1},
    ]
    edges = [{"source":"a","target":"b","weight":1.0}]
    comms = [{"id":0,"members":["a"],"cohesion":0,"sparse":False},
             {"id":1,"members":["b"],"cohesion":0,"sparse":False}]
    r = find_insights(nodes, edges, comms)
    assert len(r["surprising"]) == 1
    s = r["surprising"][0]
    assert s["score"] >= 3  # cross-community
    # undirected, sorted key — matches graph-insights.ts:95
    assert s["key"] == "a:::b"

def test_structural_excluded():
    nodes = [{"id":"index","type":"overview","community":0,"linkCount":10},
             {"id":"x","type":"concept","community":1,"linkCount":1}]
    edges = [{"source":"index","target":"x","weight":1.0}]
    r = find_insights(nodes, edges, [{"id":i,"members":[n["id"]],"cohesion":0,"sparse":False} for i,n in enumerate(nodes)])
    assert r["surprising"] == []

def test_isolated_gap_aggregate():
    # two isolated nodes -> ONE aggregate gap listing both ids
    nodes = [{"id":"lonely","type":"concept","community":0,"linkCount":0},
             {"id":"hermit","type":"concept","community":1,"linkCount":1}]
    r = find_insights(nodes, [], [{"id":0,"members":["lonely"],"cohesion":0,"sparse":False},
                                  {"id":1,"members":["hermit"],"cohesion":0,"sparse":False}])
    iso = [g for g in r["gaps"] if g["type"] == "isolated-node"]
    assert len(iso) == 1
    assert set(iso[0]["nodeIds"]) == {"lonely", "hermit"}

def test_sparse_community_gap():
    nodes = [{"id":n,"type":"concept","community":0,"linkCount":1} for n in ["a","b","c"]]
    comms = [{"id":0,"members":["a","b","c"],"cohesion":0.05,"sparse":True}]
    r = find_insights(nodes, [], comms)
    assert any(g["type"]=="sparse-community" for g in r["gaps"])

def test_bridge_node():
    # node 'b' connects to a(c0), c(c1), d(c2) -> 3 communities
    nodes = [{"id":"b","type":"concept","community":0,"linkCount":3},
             {"id":"a","type":"concept","community":0,"linkCount":1},
             {"id":"c","type":"concept","community":1,"linkCount":1},
             {"id":"d","type":"concept","community":2,"linkCount":1}]
    edges = [{"source":u,"target":v,"weight":3.0} for u,v in [("b","a"),("b","c"),("b","d")]]
    comms = [{"id":i,"members":[x["id"]],"cohesion":0,"sparse":False} for i,x in enumerate([{"id":i} for i in range(3)])]
    r = find_insights(nodes, edges, comms)
    assert any(g["type"]=="bridge-node" and "b" in g["nodeIds"] for g in r["gaps"])

def test_bridge_cap_at_three():
    # 5 nodes each bridging communities 0,1,2 -> only 3 bridge gaps emitted
    nodes = ([{"id": f"b{i}", "type":"concept", "community":0, "linkCount":3} for i in range(5)]
             + [{"id":"a","type":"concept","community":0,"linkCount":5},
                {"id":"c","type":"concept","community":1,"linkCount":5},
                {"id":"d","type":"concept","community":2,"linkCount":5}])
    edges = []
    for i in range(5):
        edges.append({"source":f"b{i}","target":"a","weight":3.0})
        edges.append({"source":f"b{i}","target":"c","weight":3.0})
        edges.append({"source":f"b{i}","target":"d","weight":3.0})
    comms = [{"id":i,"members":[],"cohesion":0,"sparse":False} for i in range(3)]
    r = find_insights(nodes, edges, comms)
    bridge_gaps = [g for g in r["gaps"] if g["type"] == "bridge-node"]
    assert len(bridge_gaps) == 3

def test_structural_bridge_excluded():
    # 'index' connects to 3 communities but is structural -> NOT a bridge gap
    nodes = [{"id":"index","type":"overview","community":0,"linkCount":3},
             {"id":"a","type":"concept","community":0,"linkCount":1},
             {"id":"c","type":"concept","community":1,"linkCount":1},
             {"id":"d","type":"concept","community":2,"linkCount":1}]
    edges = [{"source":"index","target":"a","weight":3.0},
             {"source":"index","target":"c","weight":3.0},
             {"source":"index","target":"d","weight":3.0}]
    comms = [{"id":i,"members":[],"cohesion":0,"sparse":False} for i in range(3)]
    r = find_insights(nodes, edges, comms)
    bridge_gaps = [g for g in r["gaps"] if g["type"] == "bridge-node"]
    assert bridge_gaps == []

def test_gap_limit_eight():
    # 10 sparse communities + isolated + bridges must still cap at 8 gaps total
    nodes = [{"id":f"n{i}","type":"concept","community":i,"linkCount":0} for i in range(10)]
    comms = [{"id":i,"members":[f"n{i}"],"cohesion":0.05,"sparse":True} for i in range(10)]
    r = find_insights(nodes, [], comms)
    assert len(r["gaps"]) <= 8

def test_low_score_edge_excluded():
    # single low-weight edge within same community + same type, both well-linked (no peripheral-hub signal)
    # -> only +1 (low-weight) -> score 1, excluded (< 3)
    nodes = [{"id": "a", "type": "concept", "community": 0, "linkCount": 3},
             {"id": "b", "type": "concept", "community": 0, "linkCount": 3}]
    edges = [{"source": "a", "target": "b", "weight": 1.0}]  # only low-weight +1 => score 1
    comms = [{"id": 0, "members": ["a", "b"], "cohesion": 1.0, "sparse": False}]
    r = find_insights(nodes, edges, comms)
    assert r["surprising"] == []
