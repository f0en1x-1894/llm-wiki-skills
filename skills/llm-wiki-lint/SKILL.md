---
name: llm-wiki-lint
description: This skill audits the health of an llm-wiki knowledge base and reports or applies fixes. Use it when the user says "lint the wiki", "health check", "find broken links", or "what needs fixing" to detect orphaned pages, broken wikilinks, dead-end pages, semantic contradictions or stale content, and missing cross-references. Runs report-only by default; pass --fix to switch to act-and-report mode that previews a dry-run diff and requires explicit confirmation before any write (correct broken links, add cross-references, remove dead links).
---

# llm-wiki-lint

The health-audit skill for the `llm-wiki-*` family. Scan the `wiki/` tree for
structural decay — orphans, broken links, dead-ends, missing cross-references —
plus LLM-judged semantic issues (contradictions, stale content, important-but-
unpaged concepts). Produce a ranked report by default; in `--fix` mode, preview
every proposed write as a dry-run diff and apply none until the user confirms.

Resolve the project root, `purpose.md`, `schema.md`, and LLM provider config via
`llm-wiki-core`'s config-resolution protocol before starting. Read `purpose.md`
first so the audit frames issues against the project's actual scope and key
questions — a page that looks orphaned may be intentionally peripheral, and a
concept that looks missing may be out of scope. Semantic checks (phase 4) require
an LLM provider; structural checks (phases 1, 2, 3, 5) do not and run on any
wiki regardless of provider availability.

## Report-only vs --fix mode

Two operating modes, selected by the user's invocation:

- **Report-only (default).** Produce a health report listing every issue found,
  each with its page, severity, and a suggested fix. Write nothing to `wiki/`.
  Append one summary line to `wiki/log.md` recording that a lint pass ran and
  the issue counts. This is what "lint the wiki" / "health check" / "what needs
  fixing" triggers.
- **`--fix` (act-and-report).** Compute the same issues, then build a dry-run
  preview of every proposed edit — rewritten broken-link targets, appended
  cross-reference wikilinks, removed dead links — as a unified diff. Present the
  full diff to the user and apply **nothing** until they explicitly confirm.
  On confirmation, apply the writes, bump `dataVersion.json`, and append a
  `log.md` line recording what changed. On refusal, discard the diff and write
  nothing beyond the report. Never apply a fix silently, never apply a subset
  without re-confirming, and never edit `raw/`.

## Retrieval discipline

Do not read every page end-to-end. The audit is a scan, not a full ingest, and
context budget must be preserved for the semantic phase. Use the core retrieval
primitives from `llm-wiki-core`:

- **Frontmatter-scoped `Grep`** to enumerate pages and their link fields without
  touching bodies. `type:`, `related:`, `sources:`, and the `[[wikilink]]` bodies
  are all grepable. Build the page inventory and the inbound/outbound link graph
  from grep results first.
- **Section-anchored `Read`** with `offset`/`limit` when a candidate page needs
  body inspection — read the first 500 characters (the same preview window the
  semantic phase uses) or the `## Related` section, not the whole file.
- **Reserve full-page reads** for the semantic phase, where cross-page claim
  comparison genuinely requires body content, and cap them at the suggestion
  token window (4000 characters per page — see `references/lint-thresholds.md`).

## Check pipeline

Run the five checks in order. Each emits `LintResult` entries tagged with a
`type` (`orphan`, `broken-link`, `no-outlinks`, `semantic`) and a `severity`
(`warning` for broken links and semantic warnings, `info` for the rest). Exclude
`index.md` and `log.md` from orphan and dead-end checks — they are navigation
files that legitimately stand alone.

### 1. Orphaned pages

A page is orphaned when zero other pages link to it. Build the inbound-link count
by scanning every page's `[[wikilinks]]` and resolving each target case- and
separator-insensitively against the slug map (a `[[Transformer]]` link counts
toward `transformer.md`). Any content page (excluding `index.md`, `log.md`) whose
inbound count is zero is flagged `type: orphan, severity: info`.

Suggested fix: add a `[[wikilink]]` to the orphan from the most related other
page, found via the related-page scoring model (phase 5, threshold 0.08). When no
page scores above the threshold, report the orphan without a suggestion — forcing
a link from an unrelated page degrades the graph.

### 2. Broken links

A `[[target]]` is broken when no page resolves to it (neither the full path nor
the basename matches a slug in the map, case-insensitively). For each broken
target, suggest a replacement by scoring every existing page as a candidate with
the lint script:

```
python llm-wiki-lint/scripts/lint_score.py --target <broken-target> \
  --candidates-file <candidates.json>
```

Build `candidates.json` as a JSON array of every wiki page (excluding the page
that owns the broken link), each shaped `{"slug": "...", "title": "...",
"path": "...", "folder": "..."}`. Set `folder` to the candidate's top-level
`wiki/` subdirectory (e.g. `entities`, `concepts`) and, to enable the same-folder
bonus, also include `"targetFolder": "<source page's folder>"` on each candidate.
The script prints a JSON array of candidates scoring at or above the broken-link
threshold `0.74`, sorted descending by score, each with its `score` and `reasons`.

The scoring tiers, in priority order: an exact basename match (normalized,
case- and separator-insensitive) scores `0.96`; a containment match (one side's
normalized form is a substring of the other) scores `0.82`; otherwise a Jaccard
token-overlap score is computed, with single-character CJK tokens weighted
`0.35` instead of `1.0`, plus a `+0.08` same-folder bonus when the candidate and
source share a top-level folder. The exact algorithm, every constant, and the
candidate JSON contract are in `references/lint-thresholds.md`.

Take the top-scoring candidate as `suggestedTarget`. When no candidate reaches
`0.74`, report the broken link without a suggestion — the target may genuinely
not exist and warrant a stub page rather than a retarget.

### 3. No-outlinks (dead-ends)

A page with zero outbound `[[wikilinks]]` is a dead end. Flag it
`type: no-outlinks, severity: info`. Dead-ends strand readers; the suggested fix
is a `[[wikilink]]` to the most related other page via the related-page scoring
model (phase 5, threshold 0.08). A page that is genuinely terminal (a leaf
entity with nothing to connect to) may be reported without a suggestion.

### 4. Semantic issues

Structural checks find graph decay; semantic checks find knowledge decay. This
phase requires LLM judgment and an LLM provider (resolve via `llm-wiki-core`;
if none is configured, skip this phase and note the skip in the report). Build a
compact summary of each page — frontmatter plus the first 500 characters of body
— and ask the LLM, as a wiki quality analyst, to identify only genuine issues of
four kinds:

- **contradiction** — two or more pages make conflicting claims.
- **stale** — information that appears outdated or superseded.
- **missing-page** — an important concept is heavily referenced but has no
  dedicated page.
- **suggestion** — a question or source worth adding to the wiki.

Constrain the LLM to emit each issue in the `---LINT: type | severity | title---`
block format with a `PAGES:` line naming affected pages, and to output nothing
else. Parse the blocks into `type: semantic` results carrying the affected pages.
Instruct the LLM not to invent problems — a clean wiki should return few or zero
semantic results. Honor the wiki's working language: sample the concatenated
summaries to detect it and direct the LLM to respond in kind.

### 5. Cross-reference enrichment

After structural and semantic issues are found, look for missing links that are
not yet broken — pairs of pages that are topically related but unlinked. For each
page, score every other page with the related-page model: token overlap (Jaccard,
single-CJK tokens weighted `0.35`) divided by the geometric mean of the two
pages' token counts, plus a `+0.08` same-folder bonus. Any pair scoring at or
above the related-page threshold `0.08` — and not already linked in either
direction — is a candidate cross-reference. Surface the top candidates per page
as `info`-severity enrichment suggestions. The scoring formula and the threshold
are in `references/lint-thresholds.md`; this is the same model phases 1 and 3 use
to pick an orphan's rescuer or a dead-end's outgoing link.

## Applying fixes (--fix mode)

When the user invokes `--fix`, collect every actionable issue into a change set
and present it as a single dry-run diff before writing. The three fix actions:

- **Correct broken links.** For each broken `[[target]]` with a `suggestedTarget`
  scoring ≥ `0.74`, rewrite the wikilink in place to point at the suggestion,
  preserving any `|alias`. Apply the rewrite with a targeted string replace, not
  a full-file rewrite, so surrounding content is untouched.
- **Add cross-references.** For orphan rescues, dead-end outgoing links, and
  enrichment pairs above `0.08`, append a `- [[target]]` line under the page's
  `## Related` heading — creating the heading if absent. Never duplicate a link
  that already exists.
- **Remove dead links.** When a broken link has no viable suggestion and the user
  confirms removal, delete the `[[target]]` (and its list bullet if it stands
  alone) rather than leaving a dangling reference. Prefer retargeting over
  removal when a suggestion exists.

Do not auto-create stub pages for missing targets during `--fix` unless the user
explicitly asks — stub creation is an ingest decision, route it to
`llm-wiki-ingest`. After confirmed writes, bump `.llm-wiki/dataVersion.json` (the
graph materially changed) and append a `log.md` line recording the fix counts.
Hand any semantic `missing-page` result to `llm-wiki-ingest` for follow-up rather
than creating the page from within this skill.

## Pointers

- **Every threshold, the scoring algorithm, the `lint_score.py` CLI, and the
  candidate JSON contract**: `references/lint-thresholds.md`.
- **Config resolution, frontmatter contract, page types, link normalization,
  retrieval primitives, `dataVersion.json`**: `llm-wiki-core` and
  `references/conventions.md`.
- **New-page creation and source filing**: `llm-wiki-ingest` (route stub and
  missing-page requests there).
- **Merges, demotions, and stale-page archival**: `llm-wiki-cleanup`.
