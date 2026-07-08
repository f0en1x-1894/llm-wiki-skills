#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# Ported from the llm_wiki TypeScript source (src/lib/*.ts).
# Licensed under GPL-3.0-only; see LICENSE for details.
"""SHA256 ingest cache. Ports src/lib/ingest-cache.ts.

Cache: <project>/.llm-wiki/ingest-cache.json = {"entries": {filename: {hash, timestamp, filesWritten}}}
A hit requires hash match AND every filesWritten entry exists on disk.
"""
import argparse, hashlib, json, os, sys, time

def _cache_path(project):
    return os.path.join(project, ".llm-wiki", "ingest-cache.json")

def _load(project):
    try:
        with open(_cache_path(project), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"entries": {}}

def _save(project, cache):
    os.makedirs(os.path.dirname(_cache_path(project)), exist_ok=True)
    with open(_cache_path(project), "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2)

def _sha256(content):
    return hashlib.sha256(content.encode("utf-8")).hexdigest()

def _abs(project, path):
    if os.path.isabs(path):
        return path
    return os.path.join(project, path.replace("\\", "/"))

def check(project, source, content):
    cache = _load(project)
    entry = cache.get("entries", {}).get(source)
    if not entry:
        return {"hit": False, "filesWritten": []}
    if entry["hash"] != _sha256(content):
        return {"hit": False, "filesWritten": []}
    for fp in entry.get("filesWritten", []):
        if not os.path.isfile(_abs(project, fp)):
            return {"hit": False, "filesWritten": []}
    return {"hit": True, "filesWritten": entry.get("filesWritten", [])}

def save(project, source, content, files_written, now_ms=None):
    cache = _load(project)
    cache.setdefault("entries", {})[source] = {
        "hash": _sha256(content),
        "timestamp": int(now_ms if now_ms is not None else time.time() * 1000),
        "filesWritten": files_written,
    }
    _save(project, cache)
    return {"ok": True}

def remove(project, source):
    cache = _load(project)
    cache.get("entries", {}).pop(source, None)
    _save(project, cache)
    return {"ok": True}

def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--project", required=True)
    c.add_argument("--source", required=True)
    g = c.add_mutually_exclusive_group(required=True)
    g.add_argument("--content")
    g.add_argument("--content-file")
    s = sub.add_parser("save")
    s.add_argument("--project", required=True); s.add_argument("--source", required=True)
    g2 = s.add_mutually_exclusive_group(required=True); g2.add_argument("--content"); g2.add_argument("--content-file")
    s.add_argument("--files", default="")
    s.add_argument("--now-ms", type=int, default=None)
    r = sub.add_parser("remove")
    r.add_argument("--project", required=True); r.add_argument("--source", required=True)
    a = p.parse_args()
    if a.cmd == "check":
        content = a.content if a.content is not None else open(a.content_file, encoding="utf-8").read()
        print(json.dumps(check(a.project, a.source, content)))
    elif a.cmd == "save":
        content = a.content if a.content is not None else open(a.content_file, encoding="utf-8").read()
        files = [f for f in a.files.split(",") if f]
        print(json.dumps(save(a.project, a.source, content, files, a.now_ms)))
    elif a.cmd == "remove":
        print(json.dumps(remove(a.project, a.source)))

if __name__ == "__main__":
    main()
