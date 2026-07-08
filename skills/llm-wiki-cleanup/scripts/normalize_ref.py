#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2024-2026 Yong Su
# Ported from the llm_wiki TypeScript source (src/lib/*.ts).
# Licensed under GPL-3.0-only; see LICENSE for details.
"""Wikilink ref normalization + dead-link cleanup. Ports src/lib/wiki-cleanup.ts."""
import argparse, json, re

WIKILINK_RE = re.compile(r"\[\[([^\]|]+?)(?:\|([^\]]+))?\]\]")
INDEX_ENTRY_RE = re.compile(r"^\s*[-*]\s*\[\[([^\]|]+?)(?:\|[^\]]+)?\]\]")


def normalize_wiki_ref_key(s):
    n = s.strip().replace("\\", "/")
    leaf = n.split("/")[-1]
    if leaf.lower().endswith(".md"):
        leaf = leaf[:-3]
    return re.sub(r"[\s\-_]+", "", leaf.lower())


def build_deleted_keys(infos):
    keys = set()
    for info in infos:
        if info.get("slug"):
            keys.add(normalize_wiki_ref_key(info["slug"]))
        if info.get("title"):
            keys.add(normalize_wiki_ref_key(info["title"]))
    return sorted(keys)


def clean_index_listing(text, deleted_keys):
    if not deleted_keys:
        return text
    kset = set(deleted_keys)
    lines = []
    for line in text.split("\n"):
        m = INDEX_ENTRY_RE.match(line)
        if m and normalize_wiki_ref_key(m.group(1).strip()) in kset:
            continue
        lines.append(line)
    return "\n".join(lines)


def strip_deleted_wikilinks(text, deleted_keys):
    if not deleted_keys:
        return text
    kset = set(deleted_keys)
    def repl(m):
        target, display = m.group(1), m.group(2)
        if normalize_wiki_ref_key(target.strip()) in kset:
            return display if display is not None else target
        return m.group(0)
    return WIKILINK_RE.sub(repl, text)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--text-file", required=True)
    p.add_argument("--deleted-keys", required=True)
    p.add_argument("--mode", choices=["index", "wikilinks"], required=True)
    a = p.parse_args()
    text = open(a.text_file, encoding="utf-8").read()
    keys = a.deleted_keys.split(",") if a.deleted_keys else []
    out = clean_index_listing(text, keys) if a.mode == "index" else strip_deleted_wikilinks(text, keys)
    print(json.dumps({"text": out}))


if __name__ == "__main__":
    main()
