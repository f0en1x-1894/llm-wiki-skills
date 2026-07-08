# Ingest Cache

The reference for the SHA256 ingest cache that makes `llm-wiki-ingest`
idempotent. `SKILL.md` summarizes the three operations; this file defines the
cache file shape, the entry shape, the hash algorithm, the stale-file
invalidation rule, and the exact CLI. The script
`llm-wiki-ingest/scripts/ingest_cache.py` is the source of truth — its
argparse is authoritative and the prose here mirrors it exactly.

## Cache Location and Shape

The cache lives at `<project-root>/.llm-wiki/ingest-cache.json`. The
`.llm-wiki/` directory is machine-managed runtime state (per `llm-wiki-core`);
never hand-edit it. The file shape is:

```json
{
  "entries": {
    "<source-id>": {
      "hash": "<sha256-hex>",
      "timestamp": 1719244800000,
      "filesWritten": [
        "wiki/sources/karpathy-2024-llm-wiki.md",
        "wiki/concepts/kv-cache.md",
        "wiki/entities/andrej-karpathy.md"
      ]
    }
  }
}
```

- The top-level object has a single key, `entries`, mapping a **source-id** to
  its cache entry.
- **source-id** is the stable identifier passed via `--source`. Use the source's
  path relative to the project root (e.g. `raw/sources/karpathy-2024-llm-wiki.md`)
  or a slug; it must be consistent across `check`, `save`, and `remove` for the
  same source.
- **entry shape** is exactly `{ hash, timestamp, filesWritten }` — no other keys.

## Entry Fields

| Field | Type | Semantics |
|-------|------|-----------|
| `hash` | string (hex) | SHA256 of the source's UTF-8 content (see below). |
| `timestamp` | integer (ms) | Unix epoch milliseconds when the entry was saved. Set from `--now-ms` when provided, else `time.time() * 1000`. |
| `filesWritten` | list[string] | Every `wiki/` file path the generation pass wrote or modified for this source, relative to the project root (or absolute). Drives stale-file invalidation. |

## Hash Algorithm

The hash is `SHA256` of the source content encoded as UTF-8:

```python
hashlib.sha256(content.encode("utf-8")).hexdigest()
```

The content hashed is the **parsed text** actually fed to the analysis pass, not
the raw bytes of a binary file. For a plain-text/markdown source this is the file
contents; for a PDF it is the markdown returned by `llm-wiki-parse`. Hashing the
parsed text means a re-parse that yields identical text is a cache hit even if
the underlying binary differs trivially (metadata, whitespace in the original).

`--content` passes the text inline; `--content-file` passes a path the script
reads as UTF-8. The two are mutually exclusive and one is required for `check`
and `save`. The script computes the same hash from either.

## Stale-File Invalidation Rule

A cache **hit** requires BOTH conditions:

1. The stored `hash` equals the SHA256 of the current content, AND
2. Every path in `filesWritten` still exists on disk.

If either fails, `check` returns `{ "hit": false, "filesWritten": [] }` and the
source is treated as not ingested. This second condition is the stale-file
invalidation: it catches the case where a page written by a prior ingest was
later deleted (by `llm-wiki-cleanup`, a manual edit, or a rebuild) even though
the source content is unchanged. Without it, a hit would silently skip
re-creating the deleted page, leaving the wiki with a dangling `sources[]`
reference and no page.

Paths in `filesWritten` are resolved relative to the project root (absolute
paths are used as-is); backslashes are normalized to forward slashes before the
existence check.

## CLI

All three subcommands take `--project` (the project root) and `--source` (the
source-id). The script prints a single JSON object on stdout and exits 0.

### check

```
python llm-wiki-ingest/scripts/ingest_cache.py check \
  --project <root> \
  --source <source-id> \
  (--content <text> | --content-file <path>)
```

`--content` and `--content-file` are mutually exclusive and one is required.
Output:

```json
{ "hit": true, "filesWritten": ["wiki/sources/...md", "..."] }
```

On a miss (no entry, hash mismatch, or a missing file):

```json
{ "hit": false, "filesWritten": [] }
```

Run `check` in Before You Start. On `hit: true`, skip the LLM passes entirely.
On `hit: false`, proceed to the two-step flow.

### save

```
python llm-wiki-ingest/scripts/ingest_cache.py save \
  --project <root> \
  --source <source-id> \
  (--content <text> | --content-file <path>) \
  --files <comma-separated-paths> \
  [--now-ms <integer>]
```

- `--content` / `--content-file` — mutually exclusive, one required (same as
  `check`); the content is hashed for the entry.
- `--files` — comma-separated list of `wiki/` paths written by the generation
  pass. Becomes `filesWritten`. Empty entries are filtered out; an empty string
  yields `filesWritten: []` (valid, but defeats stale-file invalidation, so
  always pass the real list).
- `--now-ms` — optional Unix epoch milliseconds for `timestamp`. Omit to use the
  current wall-clock time.

Output:

```json
{ "ok": true }
```

Run `save` exactly once, after the generation pass has written and verified all
pages. This is the final step of a successful job; until it runs the source is
not considered ingested and a retry redoes the work.

### remove

```
python llm-wiki-ingest/scripts/ingest_cache.py remove \
  --project <root> \
  --source <source-id>
```

Deletes the entry for `--source` (no-op if absent). Output:

```json
{ "ok": true }
```

Run `remove` when a source is purged from `raw/`, so a future re-ingest of a
different source at the same path is not falsely treated as a hit. `remove` does
not delete the `wiki/` pages that cited the source — that re-evaluation is
`llm-wiki-cleanup`'s job, driven by the now-dangling `sources[]` references.

## Interaction with the Serial Queue

The cache is consulted before the project lock is released back to the queue:
`check` runs under the lock, and on a hit the job exits immediately without an
LLM call, freeing the queue for the next source. `save` runs under the lock as
the job's final step. Because the queue is serial per project, there is no race
between a `check` and a `save` for the same source — no locking beyond the
project lock is needed on the cache file itself.
