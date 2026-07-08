# llm-wiki Conventions

The authoritative reference for every structural rule a llm-wiki project follows.
`SKILL.md` summarizes these; this file defines them. When a sibling `llm-wiki-*`
skill needs a rule, it points here rather than restating it.

## Frontmatter Field Semantics

Every wiki page begins with a YAML frontmatter block delimited by `---`. Fields are
categorized as required-on-all, required-on-source-pages, and optional.

### Required on all pages

| Field | Type | Semantics |
|-------|------|-----------|
| `type` | string (enum) | One of `entity`, `concept`, `source`, `query`, `comparison`, `synthesis`, `overview`. Drives the page's directory placement and graph node typing. Must match the directory the page lives in. |
| `title` | string | Human-readable title. Free-form; used as the display label in `index.md` and the graph. |
| `tags` | list[string] | Controlled-vocabulary tags from the project's tag taxonomy. Lowercase, kebab-case. Used for filtering, graph colorization, and Dataview queries. |
| `related` | list[string] | `[[wikilinks]]` to closely related pages. Represents strong, editorially-chosen affinity (not every co-mentioned page). Drives the graph's `related` edges. |
| `sources` | list[string] | Source slugs or paths that back this page's claims. **This is the provenance chain.** A page with no `sources[]` is unsourced opinion and must be flagged during lint. When a listed source is deleted, every page citing it must be re-evaluated. |
| `created` | string (ISO date) | `YYYY-MM-DD` the page was first written. Set once; never rewritten. |
| `updated` | string (ISO date) | `YYYY-MM-DD` of the last substantive edit. Bumped on every meaningful content change (not on whitespace tweaks). |

### Additional fields required on `source` pages

| Field | Type | Semantics |
|-------|------|-----------|
| `authors` | list[string] | Author names as they appear on the source. Used to build the `author-year-slug` filename. |
| `year` | integer | Four-digit publication year. Used in the filename and for chronological sorting. |
| `url` | string | Canonical URL when the source is web-based. Omit for offline-only sources. |
| `venue` | string | Publication venue (journal, conference, blog, book, etc.) when applicable. |

### Optional fields

| Field | Type | Semantics |
|-------|------|-----------|
| `aliases` | list[string] | Alternate names/titles for an entity or concept. Each alias is also normalized so `[[alias]]` resolves to the page. |
| `status` | string | Lifecycle hint for lint (e.g. `draft`, `stable`, `stale`). Not a workflow state machine — advisory only. |
| `summary` | string | One-line description used in `index.md`. If absent, the first non-heading line of the body is used. |

### Example (source page)

```yaml
---
type: source
title: "The LLM Wiki Pattern"
tags: [knowledge-management, llm, wiki]
related: [[rag-vs-wiki], [memex]]
sources: [raw/sources/karpathy-2024-llm-wiki.md]
authors: [Andrej Karpathy]
year: 2024
url: https://example.com/llm-wiki
venue: blog
created: 2026-06-24
updated: 2026-06-24
---
```

## Wikilink Normalization — `normalize_wiki_ref_key`

Wikilinks resolve case- and separator-insensitively. The canonical normalization
function is `normalize_wiki_ref_key`. Every link target and every page slug/title is
passed through it before comparison, so `[[KV-Cache]]`, `[[kv_cache]]`, `[[KV Cache]]`,
and `[[kv-cache]]` all map to the same key.

### Exact algorithm

Apply these steps in order to a raw link target string `s`:

1. **Trim** — strip leading and trailing whitespace: `s.strip()`.
2. **Backslash to slash** — replace every `\` with `/`: `.replace("\\", "/")`. This
   makes Windows-style paths equivalent to POSIX paths.
3. **Take the leaf** — split on `/` and keep the last segment: `.split("/")[-1]`. A
   link like `[[concepts/kv-cache]]` reduces to `kv-cache`; only the leaf matters.
4. **Strip trailing `.md` (case-insensitive)** — if the leaf ends with `.md` in any
   case, remove those three characters: when `leaf.lower().endswith(".md")`, set
   `leaf = leaf[:-3]`. So `KV-Cache.md` → `KV-Cache`.
5. **Lowercase** — convert to lowercase: `.lower()`.
6. **Remove all whitespace, hyphens, and underscores** — collapse every run of
   characters matching `[\s\-_]+` to nothing: `re.sub(r"[\s\-_]+", "", leaf.lower())`.
   Spaces, tabs, newlines, hyphens, and underscores are all erased.

**Punctuation other than whitespace/hyphen/underscore is preserved.** Commas, periods,
colons, parentheses, and CJK characters pass through untouched (after lowercasing, which
is a no-op for non-Latin scripts).

### Reference implementation

```python
import re

def normalize_wiki_ref_key(s):
    n = s.strip().replace("\\", "/")
    leaf = n.split("/")[-1]
    if leaf.lower().endswith(".md"):
        leaf = leaf[:-3]
    return re.sub(r"[\s\-_]+", "", leaf.lower())
```

### Worked examples

| Input | Step-by-step | Key |
|-------|--------------|-----|
| `KV Cache` | trim → no `\` → leaf `KV Cache` → not `.md` → lowercase `kv cache` → erase `[\s\-_]+` | `kvcache` |
| `Hello, World` | trim → leaf `Hello, World` → lowercase `hello, world` → erase spaces (comma kept) | `hello,world` |
| `concepts/kv-cache.md` | trim → `\`→`/` (none) → leaf `kv-cache.md` → strip `.md` → `kv-cache` → lowercase → erase hyphen | `kvcache` |
| `KV-Cache` | leaf `KV-Cache` → lowercase `kv-cache` → erase hyphen | `kvcache` |
| `kv_cache` | leaf `kv_cache` → lowercase → erase underscore | `kvcache` |
| `react.js` | leaf `react.js` → lowercase `react.js` → no whitespace/hyphen/underscore to erase (period kept) | `react.js` |

Note how `KV Cache`, `KV-Cache`, `kv_cache`, and `concepts/kv-cache.md` all collapse to
`kvcache` — this is exactly the case/separator-insensitivity the link resolver relies on.
The period in `react.js` survives because `.` is not in the erased character class.

### What this means for page authors

- You may link with any casing or separator style; resolution is uniform.
- To disambiguate two pages whose slugs normalize to the same key, make them differ in
  preserved characters or in surviving letter content. `react` (the library) and
  `react.js` normalize to distinct keys — `react` vs `react.js` — because the period
  survives the erase step. Likewise `react-library` and `react-psychology` differ
  (`reactlibrary` vs `reactpsychology`) because their second tokens' letters survive
  even though the hyphen is erased. Two slugs that differ *only* in case or separator
  (e.g. `KV-Cache` vs `kv_cache`) will collide and must not both exist.

## Navigation File Formats

### `index.md` — content catalog

A flat, categorized catalog of every page in the wiki. One line per page, grouped under
type headings. The LLM updates it on every ingest.

**Entry format:**

```
- [[slug]] — one-line description
```

The description is a single line (no trailing punctuation required), typically drawn from
the page's `summary` frontmatter or its first sentence. Example section:

```markdown
## Concepts

- [[kv-cache]] — how key-value caching speeds autoregressive decoding
- [[rag-vs-wiki]] — retrieval-at-query-time vs compiled persistent knowledge
- [[memex]] — Vannevar Bush's 1945 vision of associative personal knowledge

## Sources

- [[karpathy-2024-llm-wiki]] — proposes the LLM-maintained wiki pattern
```

When a page is deleted, its `index.md` line is removed by matching the normalized key of
the `[[slug]]` against the deleted page's key (see the cleanup script). Entries are
matched by normalized key, so casing/separator differences do not strand dead lines.

### `log.md` — chronological record

An append-only log of operations (ingests, queries, lint passes, rebuilds). Each entry
is a dated heading followed by bulleted detail.

**Entry format:**

```markdown
## [YYYY-MM-DD] action | subject

- bullet detail
- bullet detail
```

The heading **must** start with `## [` so the log is parseable with simple tools. The
canonical one-liner for recent activity:

```sh
grep "^## \[" log.md | tail -5
```

returns the last five entries' headers. The `action` token (e.g. `ingest`, `query`,
`lint`, `rebuild`) and a `| subject` summary follow the date inside the brackets-free
suffix. Example:

```markdown
## [2026-06-24] ingest | Karpathy LLM Wiki essay

- Added source page [[karpathy-2024-llm-wiki]]
- Updated [[rag-vs-wiki]] with the compiled-vs-retrieved distinction
- Bumped dataVersion to 14
```

Never rewrite or reorder historical entries — `log.md` is the timeline. Corrections go in
a new dated entry, not by editing the past.

### `overview.md` — regenerated map

A high-level synthesis of the whole wiki, **regenerated** (not hand-edited) whenever the
wiki's shape changes materially. Regeneration rules:

- **Trigger:** regenerate after any ingest that adds or removes pages, after a lint pass
  that merges/splits pages, or when `dataVersion` increments. A pure query (read-only)
  does not trigger regeneration.
- **Content:** a short narrative of the wiki's current scope, the major themes/communities
  (sourced from the graph's community detection), the most-connected hub pages, and any
  known gaps or contradictions flagged by lint. It is a map, not a duplicate of `index.md`.
- **Provenance:** every claim in `overview.md` must trace to existing wiki pages; it
  introduces no new primary claims. If a gap is noted, it must also appear in a lint report.
- **Staleness:** if `overview.md`'s recorded `dataVersion` (in its frontmatter) is behind
  `dataVersion.json`, it is stale and must be regenerated before being served to a query.

`overview.md` is the one page allowed to be fully machine-written on every regeneration;
treat it as a derived artifact, not a curated page.

## Retrieval Primitives

Prefer scoped retrieval to keep context budgets lean. Escalate to broader reads only when
the scoped approach is insufficient.

| Goal | Preferred tool | Scope | When to escalate |
|------|----------------|-------|------------------|
| Find pages of a given type | `Grep` | frontmatter `type:` field | Escalate to reading `index.md` only if frontmatter is malformed. |
| Find pages citing a source | `Grep` | frontmatter `sources:` field | Escalate to body `Grep` only if provenance is also inline. |
| Find pages by tag | `Grep` | frontmatter `tags:` field | Escalate to `index.md` only for cross-tag intersections. |
| Read a known page's relevant part | `Read` | `offset`/`limit` on the section | Escalate to full-file `Read` only when the section boundary is unclear. |
| Survey the whole wiki | `Read` `index.md` | catalog only | Escalate to per-page reads selectively, never all at once. |
| Answer a question | `Grep` candidates → `Read` sections | scoped | Escalate to full-wiki read only under the token cap below. |

**Token cap on full-wiki reads.** A "full-wiki read" (reading many page bodies in one
operation) is bounded by the configured context budget. Compute the budget with the
context-budget allocator using `config.json`'s `maxContextSize` (in characters). The
allocator reserves 15% for the response, 5% for the index, and 50% for page bodies,
capping any single page at the derived `maxPageSize` (floor 5,000 characters). Never
exceed the page-body budget in a single retrieval pass; if more is needed, narrow the
query or run multiple scoped passes. When `maxContextSize` is absent, default to
204,800 characters.

**Rule of thumb:** a frontmatter-scoped `Grep` plus a section-anchored `Read` answers
most questions at a fraction of the token cost of reading whole pages. Reach for
full-page reads only when the section needed cannot be located by heading, and reach for
full-wiki reads only when no frontmatter signal narrows the candidate set.

## `config.json` Schema

LLM provider and runtime configuration lives at `<root>/.llm-wiki/config.json`. When
absent, fall back to environment variables; when both are absent, prompt the user.

```json
{
  "provider": "anthropic",
  "apiKey": "sk-...",
  "model": "claude-sonnet-4",
  "maxContextSize": 204800,
  "language": "en",
  "embeddingConfig": {
    "provider": "openai",
    "model": "text-embedding-3-small",
    "apiKey": "sk-..."
  },
  "searchApiConfig": {
    "provider": "tavily",
    "apiKey": "tvly-..."
  }
}
```

| Field | Type | Required | Semantics |
|-------|------|----------|-----------|
| `provider` | string | yes | LLM provider id (e.g. `anthropic`, `openai`). Determines the API client used for synthesis. |
| `apiKey` | string | yes* | API key for `provider`. *May be supplied via environment variable instead; never log or echo it. |
| `model` | string | yes | Model identifier for the chosen provider (e.g. `claude-sonnet-4`). |
| `maxContextSize` | integer | yes | Maximum context window in **characters** (not tokens). Drives the context-budget allocator. Default 204,800 when absent. |
| `language` | string | yes | Default output language for wiki content (ISO code, e.g. `en`, `zh`, `ja`). Ingest and query produce content in this language unless a page overrides. |
| `embeddingConfig` | object | no | Configuration for the embedding backend used by hybrid/vector search. Omit to fall back to BM25-only search. |
| `searchApiConfig` | object | no | Configuration for a web-search API used by the research/deep-research skills. Omit to disable autonomous web research. |

### `embeddingConfig` (optional)

| Field | Type | Semantics |
|-------|------|-----------|
| `provider` | string | Embedding provider id. |
| `model` | string | Embedding model identifier. |
| `apiKey` | string | API key for the embedding provider (may differ from the main `apiKey`). |

### `searchApiConfig` (optional)

| Field | Type | Semantics |
|-------|------|-----------|
| `provider` | string | Search provider id (e.g. `tavily`). |
| `apiKey` | string | API key for the search provider. |

### Resolution order

1. Read `<root>/.llm-wiki/config.json`.
2. For any missing required field, check the corresponding environment variable.
3. If a required field is still absent, prompt the user. Never silently default a
   provider, model, or key — a wrong default produces silently wrong output.

Never write `apiKey` values to `log.md`, page bodies, or any `wiki/` file. Credentials
stay in `config.json` (or env) only.
