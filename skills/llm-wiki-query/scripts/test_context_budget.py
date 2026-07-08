# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# This file tests a Python port of the llm_wiki TypeScript source.
# Licensed under GPL-3.0-only; see LICENSE for details.
# test_context_budget.py
import json, subprocess, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from context_budget import compute_context_budget

def test_default_when_falsy():
    b = compute_context_budget(0)
    assert b["maxCtx"] == 204800
    assert b["responseReserve"] == 30720      # 204800*0.15
    assert b["indexBudget"] == 10240          # 204800*0.05
    assert b["pageBudget"] == 102400          # 204800*0.5
    assert b["maxPageSize"] == 30720          # min(102400, max(5000, 30720))

def test_none_falls_back():
    b = compute_context_budget(None)
    assert b["maxCtx"] == 204800

def test_tiny_config_floor():
    b = compute_context_budget(8000)
    assert b["pageBudget"] == 4000
    # pageBudget < 5000 floor would exceed budget, so capped to pageBudget
    assert b["maxPageSize"] == 4000

def test_cli_emits_json():
    out = subprocess.check_output(
        [sys.executable, str(pathlib.Path(__file__).with_name("context_budget.py")), "--max-ctx", "200000"]
    ).decode()
    d = json.loads(out)
    assert d["pageBudget"] == 100000
