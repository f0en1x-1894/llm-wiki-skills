# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# This file tests a Python port of the llm_wiki TypeScript source.
# Licensed under GPL-3.0-only; see LICENSE for details.
# test_relevance.py
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from relevance import calculate_relevance

def _node(i, t="concept", sources=None, out=None, inn=None):
    return {"id": i, "title": i, "type": t, "sources": sources or [],
            "outLinks": out or [], "inLinks": inn or []}

def test_same_node_zero():
    a = _node("a")
    g = {"nodes": [a], "dataVersion": 0}
    assert calculate_relevance(a, a, g) == 0.0

def test_direct_link_both_directions():
    a = _node("a", out=["b"]); b = _node("b", out=["a"])
    g = {"nodes": [a, b], "dataVersion": 0}
    # forward+backward = 2 * 3.0 = 6.0 ; type affinity concept-concept 0.8*1.0=0.8
    assert abs(calculate_relevance(a, b, g) - (6.0 + 0.8)) < 1e-9

def test_source_overlap():
    a = _node("a", sources=["s1.pdf","s2.pdf"]); b = _node("b", sources=["s2.pdf"])
    g = {"nodes": [a, b], "dataVersion": 0}
    # 1 shared * 4.0 = 4.0 ; affinity concept-concept 0.8
    assert abs(calculate_relevance(a, b, g) - (4.0 + 0.8)) < 1e-9

def test_adamic_adar():
    # common neighbor 'hub' with degree 4 -> 1/log(4)
    import math
    hub = _node("hub", t="concept")
    a = _node("a", out=["hub"]); b = _node("b", inn=["hub"])
    # hub degree: outLinks 0 + inLinks 1 from b... build symmetric
    a = _node("a", out=["hub"], inn=["hub"])
    b = _node("b", out=["hub"], inn=["hub"])
    hub = _node("hub", inn=["a","b"], out=["a","b"])  # degree 4
    g = {"nodes": [a, b, hub], "dataVersion": 0}
    # common neighbor hub: 1/log(max(4,2)) = 1/log4 ; *1.5 ; + affinity 0.8
    expected = (1.0/math.log(4))*1.5 + 0.8
    assert abs(calculate_relevance(a, b, g) - expected) < 1e-9

def test_cli():
    import subprocess
    g = {"nodes": [_node("a"), _node("b")], "dataVersion": 0}
    gf = pathlib.Path(__file__).with_name("_g.json")
    gf.write_text(json.dumps(g))
    out = subprocess.check_output([sys.executable, str(pathlib.Path(__file__).with_name("relevance.py")),
                                   "--graph-file", str(gf), "--a", "a", "--b", "b"]).decode()
    assert "score" in json.loads(out)
    gf.unlink()
