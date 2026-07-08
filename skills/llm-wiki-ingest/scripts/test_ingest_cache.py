# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# This file tests a Python port of the llm_wiki TypeScript source.
# Licensed under GPL-3.0-only; see LICENSE for details.
# test_ingest_cache.py
import json, subprocess, sys, pathlib, tempfile, os
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import importlib.util
spec = importlib.util.spec_from_file_location("ingest_cache", pathlib.Path(__file__).with_name("ingest_cache.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def _proj(tmp):
    p = pathlib.Path(tmp) / "proj"; (p / ".llm-wiki").mkdir(parents=True); return p

def test_miss_then_hit(tmp_path):
    proj = _proj(tmp_path)
    src = "paper.pdf"
    content = "hello world"
    # first check: miss
    r = m.check(proj, src, content)
    assert r["hit"] is False
    # save with one written file
    wf = proj / "wiki" / "sources" / "paper.md"; wf.parent.mkdir(parents=True); wf.write_text("x")
    m.save(proj, src, content, ["wiki/sources/paper.md"], now_ms=1000)
    # second check: hit (file exists)
    r = m.check(proj, src, content)
    assert r["hit"] is True
    assert r["filesWritten"] == ["wiki/sources/paper.md"]

def test_stale_file_invalidates(tmp_path):
    proj = _proj(tmp_path)
    m.save(proj, "a.pdf", "c", ["wiki/sources/a.md"], now_ms=1)
    r = m.check(proj, "a.pdf", "c")  # wiki/sources/a.md does not exist
    assert r["hit"] is False

def test_remove(tmp_path):
    proj = _proj(tmp_path)
    m.save(proj, "a.pdf", "c", [], now_ms=1)
    m.remove(proj, "a.pdf")
    assert m.check(proj, "a.pdf", "c")["hit"] is False

def test_cli_save_then_check(tmp_path):
    proj = _proj(tmp_path)
    base = [sys.executable, str(pathlib.Path(__file__).with_name("ingest_cache.py"))]
    subprocess.check_call(base + ["save", "--project", str(proj), "--source", "x.pdf",
                                  "--content", "abc", "--files", "wiki/x.md", "--now-ms", "5"])
    out = subprocess.check_output(base + ["check", "--project", str(proj), "--source", "x.pdf",
                                          "--content", "abc"]).decode()
    assert json.loads(out)["hit"] is False  # wiki/x.md absent
