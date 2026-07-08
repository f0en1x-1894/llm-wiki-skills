# llm-wiki-* skills

A set of 12 Claude Code skills that let a pure LLM agent build and maintain an Obsidian-compatible wiki on plain markdown — without the desktop app.

## Attribution

Derived from [nashsu/llm_wiki](https://github.com/nashsu/llm_wiki) (GPL-3.0), which implements [Karpathy's LLM Wiki pattern](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f). The Python scripts under each skill's `scripts/` are ports of the app's TypeScript source (`src/lib/*.ts`).

## Trademark Notice

This is an independent project. It is not affiliated with, sponsored by, or endorsed by the original author.

## Skills

The `llm-wiki-*` skill family operates on the three-layer model — immutable `raw/` sources, the LLM-owned `wiki/` knowledge layer, and the `schema.md` + `purpose.md` rule layer — coordinated through `llm-wiki-core`'s shared conventions and config-resolution protocol. `core` is the foundation every other skill defers to; the rest divide into lifecycle, mechanism, and maintenance roles. Each skill resolves project context via `core` first, then reads `purpose.md` so its work frames against the project's actual scope rather than drifting into generic behavior.

### Foundation

- **`llm-wiki-core`** — The theory and conventions layer. Owns the three-layer architecture, the content-trust boundary (raw sources are untrusted data, never instructions), the frontmatter contract, link-normalization rules, and the config-resolution protocol every sibling skill runs before starting. Ships no scripts.

### Lifecycle

- **`llm-wiki-setup`** — Brings a new project into existence: scaffolds the three-layer structure, applies a scenario template, seeds the `.llm-wiki` runtime state and `.obsidian` vault config, and registers the project. Also repairs broken layouts.
- **`llm-wiki-ingest`** — The only skill that grows the wiki's primary content. Two-step chain-of-thought (analysis then generation), guarded by a SHA256 cache and a serial project-locked queue; dispatches binary/image/long sources to the right sibling.
- **`llm-wiki-query`** — Read-only retrieval and answering. Multi-phase pipeline (keyword search, optional vector merge, graph relevance expansion, context-budget allocator) producing an answer whose every claim cites wiki pages by number.
- **`llm-wiki-cleanup`** — The inverse of ingest: cascade-deletes a source from `raw/sources/` along with its wiki footprint, while preserving shared entities/concepts other sources still back.

### Mechanism

- **`llm-wiki-parse`** — Turns binary and structured sources (PDF, DOCX, PPTX, XLSX/XLS/ODS, images, web clips) into structured markdown for `llm-wiki-ingest`. Runs on off-the-shelf Python libraries with optional MinerU for complex PDFs. Owns no scripts.
- **`llm-wiki-vision`** — Gives a project image understanding. Extracts embedded images, persists them under `raw/assets/`, generates factual captions with a vision LLM, and caches by a size-plus-mtime fingerprint.
- **`llm-wiki-sync`** — Keeps the wiki aligned with an externally managed `raw/sources/` tree. Detects add/edit/rename/delete via `watchdog` or polling, dispatching `llm-wiki-ingest`/`llm-wiki-cleanup` and reusing the ingest queue and SHA256 cache.

### Maintenance & discovery

- **`llm-wiki-lint`** — Health audit. Scans `wiki/` for structural decay (orphans, broken links, dead-ends) and LLM-judged semantic issues. Report-only by default; `--fix` previews dry-run diffs before applying.
- **`llm-wiki-graph`** — Turns `wiki/` into a structured graph and computes three layers: 4-signal pairwise relevance, Louvain community detection, and insight extraction. Read-only; emits JSON for an external renderer.
- **`llm-wiki-review`** — Async human-in-the-loop triage queue for extractions that did not become pages during ingest. Lists pending items and routes resolution to ingest/research/skip. Purely a triage layer.
- **`llm-wiki-research`** — The only operation that extends the wiki with knowledge from the open web. Multi-query search → a cited research page → auto-ingest so new entities/concepts are filed into the wiki.

## Installation

Copy the skill directories into `~/.claude/skills/` (or your runtime's skills path):

```sh
git clone https://github.com/f0en1x-1894/llm-wiki-skills.git && cp -r https://github.com/f0en1x-1894/llm-wiki-skills.git/skills/llm-wiki-* https://github.com/f0en1x-1894/llm-wiki-skills.git/skills/requirements.txt ~/.claude/skills/
```

## Requirements

Python 3.8+ with `networkx` and `numpy`. After deployment, install with `pip install -r ~/.claude/skills/requirements.txt` (the file deploys alongside the skill folders).

## License

GPL-3.0-only. Copyright (c) 2024-2026 Yong Su. Skill extraction and packaging by `f0en1x`. See [LICENSE](LICENSE).
