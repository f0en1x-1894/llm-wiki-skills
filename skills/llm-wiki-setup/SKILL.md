---
name: llm-wiki-setup
description: This skill should be used when a user asks to set up my wiki, initialize llm-wiki, create a new wiki project, or repair a broken llm-wiki layout. It scaffolds a new project to the canonical three-layer structure defined by llm-wiki-core (raw sources, the LLM-owned wiki, and the schema.md plus purpose.md rule layer), applies one of five scenario templates — Research, Reading, Personal Growth, Business, or General — each pre-filling purpose.md and schema.md and adding its extra page-type directories, seeds the .llm-wiki runtime state (ingest cache, dataVersion, review and ingest queues) and the .obsidian vault config, and registers the project. It performs no ingestion; on completion it hands off to llm-wiki-ingest.
---

# llm-wiki-setup

The operation skill that brings a new llm-wiki project into existence. It owns no
scripts or references of its own — every structural rule it enforces is defined in
`llm-wiki-core` (and `references/conventions.md`), and it cites that skill rather than
restating the rules. Its output is a single initialized project directory that any other
`llm-wiki-*` skill can immediately operate on.

## When to Use

Run this skill when the user says any of:

- "set up my wiki" / "initialize llm-wiki" / "create a new wiki project"
- "scaffold a new wiki for …" / "start a research wiki for …"
- a repair request — the project exists but is missing directories, state files, or the
  `.obsidian` config, so ingest/query/graph skills refuse to run.

Do not run it for adding content to an already-initialized project — that is
`llm-wiki-ingest`. Do not run it to fix content quality — that is `llm-wiki-lint`.

## Inputs

Collect these before creating anything:

- **Project name** — becomes the project root directory name (kebab-case or a readable
  name; the skill does not force a case, but avoid spaces and path separators).
- **Target parent path** — the directory that will contain the new project root. Must be
  outside any existing llm-wiki project (do not nest projects).
- **Scenario template** — one of Research, Reading, Personal Growth, Business, General
  (see step 1).
- **Output language** — the ISO code (`en`, `zh`, `ja`, …) that ingest and query will
  produce content in. Commit to one at setup; it is recorded per-project.

If any input is missing, ask. Never guess a path or silently default a template the user
did not choose.

## What This Skill Produces

A project root laid out as three layers plus machine state, matching `llm-wiki-core`:

```
<project-root>/
├── purpose.md                 # intent — pre-filled by the template
├── schema.md                  # structure — pre-filled by the template
├── raw/
│   ├── sources/               # immutable source documents
│   └── assets/                # images, data files, attachments
├── wiki/
│   ├── entities/  concepts/  sources/  queries/  comparisons/  synthesis/
│   ├── <template extra dirs>/            # e.g. wiki/thesis/, wiki/chapters/
│   ├── index.md              # content catalog, type-group headings
│   ├── log.md                # chronological record
│   └── overview.md           # regenerated high-level map (empty at setup)
├── .llm-wiki/                 # runtime state — machine-managed, never hand-edited
│   ├── ingest-cache.json
│   ├── dataVersion.json
│   ├── review/
│   └── queue/
└── .obsidian/                 # vault config — app.json, appearance.json, core-plugins.json
```

## Steps

Execute the steps in order. Each is idempotent: re-running on a partially-created
project repairs only what is missing, so the same procedure initializes a new project
and repairs a broken one.

### 1. Pick a scenario template

Choose one template. The template decides the `purpose.md` and `schema.md` bodies and the
extra `wiki/` subdirectories beyond the six base types. Use the template content in
`references/templates.md` — it contains the canonical schema.md and purpose.md bodies for
all 5 scenarios, with shared base sections already expanded. Do not paraphrase the
template bodies; they are the single source and paraphrasing drifts the schema.

| Template | id | Best for | Extra directories |
|----------|----|----------|-------------------|
| Research | `research` | Deep-dive research with an evolving thesis | `wiki/methodology`, `wiki/findings`, `wiki/thesis` |
| Reading | `reading` | Tracking a book chapter-by-chapter | `wiki/characters`, `wiki/themes`, `wiki/plot-threads`, `wiki/chapters` |
| Personal Growth | `personal` | Goals, habits, reflections, journaling | `wiki/goals`, `wiki/habits`, `wiki/reflections`, `wiki/journal` |
| Business | `business` | Meetings, decisions, projects, stakeholders | `wiki/meetings`, `wiki/decisions`, `wiki/projects`, `wiki/stakeholders` |
| General | `general` | Anything else; a minimal blank slate | none |

When the user's intent does not clearly map to one of the first four, pick General. If
unsure, state the two candidate templates and their trade-offs in one sentence and let
the user choose — do not silently pick.

### 2. Create the directory tree

Create the project root at `<parent>/<project-name>`, then create these directories
beneath it:

- `raw/sources`, `raw/assets`
- `wiki/entities`, `wiki/concepts`, `wiki/sources`, `wiki/queries`,
  `wiki/comparisons`, `wiki/synthesis`
- every directory listed in the chosen template's `extraDirs` (each is already prefixed
  with `wiki/`)

If the project root already exists, do not fail — switch to repair mode: create every
directory in the list that is missing, and leave existing content untouched.

### 3. Write `purpose.md` and `schema.md`

Write `purpose.md` and `schema.md` from the chosen template's bodies in
`references/templates.md` at the project root. If either file already exists (for example
a generic stub from a partial earlier init), overwrite it with the template body — the
template is authoritative at setup time.

Keep the purpose/schema distinction that `llm-wiki-core` defines: `purpose.md` is intent
(goals, key questions, scope, evolving thesis); `schema.md` is structure (page types,
naming, frontmatter, links). The templates already respect this split; writing them
verbatim preserves it.

### 4. Write the navigation files

Create three files under `wiki/`. They start empty of real content — ingest and the
navigation skills populate them — but they must exist with the correct skeleton so later
skills can append rather than create.

**`wiki/index.md`** — the content catalog with one heading per base page type:

```markdown
# Wiki Index

## Entities

## Concepts

## Sources

## Queries

## Comparisons

## Synthesis
```

Templates that introduce extra page types (e.g. Research's `thesis`, Reading's
`chapters`) get their own `##` section added under the base six when those directories
first receive pages. At setup, seed only the six base sections.

**`wiki/log.md`** — the chronological record. Seed it with the setup event, using the
`## [YYYY-MM-DD] action | subject` heading format from `conventions.md` so simple tools
can parse it. Replace the date with today's:

```markdown
# Project Log

## [YYYY-MM-DD] setup | project initialized

- Created three-layer structure with the {Template} template
- Seeded .llm-wiki runtime state and .obsidian vault config
```

`log.md` is append-only; never rewrite or reorder historical entries once written.

**`wiki/overview.md`** — the regenerated map. It is empty of narrative at setup (no pages
exist yet to map) but carries full frontmatter per the contract in `conventions.md`:

```markdown
---
type: overview
title: Project Overview
tags: []
related: []
sources: []
created: YYYY-MM-DD
updated: YYYY-MM-DD
---

# Overview

<!-- Regenerated high-level map of the whole wiki. Empty at setup; a regeneration
     pass (triggered after the first ingest) fills this in. Treat as a derived
     artifact, not a curated page. -->
```

### 5. Create the `.llm-wiki` runtime state

Create the `.llm-wiki/` directory at the project root and seed its initial state. This
directory is opaque and machine-managed — `llm-wiki-core` forbids hand-editing it; the
seed values here are the only time setup writes to it.

- **`ingest-cache.json`** — the SHA-256 ingest cache. Seed empty:

  ```json
  {
    "entries": {}
  }
  ```

  Entries are keyed by source filename and record `{hash, timestamp, filesWritten}`. The
  empty seed lets the first ingest start cleanly; `llm-wiki-ingest` populates it.

- **`dataVersion.json`** — the monotonically increasing structural version. Seed at zero:

  ```json
  {
    "version": 0
  }
  ```

  Ingest and graph scripts bump this integer whenever the wiki's content graph materially
  changes; derived caches key off it to detect staleness. Leave it at 0 — the first
  content-changing operation will increment it.

- **`review/`** — empty directory. The review workflow stages pending review items here
  as `<id>.json` (consumed by `llm-wiki-review`).

- **`queue/`** — empty directory. The ingest and rebuild workflows stage queued work
  items here.

Do not create `config.json` here unless the user supplied provider credentials during
setup. If they did, write it following the schema in `conventions.md`; if not, leave it
absent — `llm-wiki-core`'s config-resolution protocol will prompt for credentials when a
skill first needs them, and silent-defaulting a provider or model is forbidden.

### 6. Generate the `.obsidian` vault config

Create `.obsidian/` at the project root and write three JSON files so the project opens
as a well-behaved Obsidian vault: attachments land in `raw/assets/`, wikilinks use the
shortest form, and graph/backlink plugins are on.

**`.obsidian/app.json`**:

```json
{
  "attachmentFolderPath": "raw/assets",
  "userIgnoreFilters": [
    ".cache",
    ".llm-wiki",
    ".superpowers"
  ],
  "useMarkdownLinks": false,
  "newLinkFormat": "shortest",
  "showUnsupportedFiles": false
}
```

`attachmentFolderPath` points at `raw/assets` so dropped images land beside the sources
that reference them, not in `wiki/`. `userIgnoreFilters` hides the machine state and
cache directories from Obsidian's file explorer so the human only sees the two content
layers. `newLinkFormat: "shortest"` matches the case- and separator-insensitive wikilink
resolution that `conventions.md` defines.

**`.obsidian/appearance.json`**:

```json
{
  "baseFontSize": 16,
  "theme": "obsidian"
}
```

**`.obsidian/core-plugins.json`** — enable the core plugins the wiki relies on:

```json
{
  "file-explorer": true,
  "global-search": true,
  "graph": true,
  "backlink": true,
  "tag-pane": true,
  "page-preview": true,
  "outgoing-link": true,
  "starred": true
}
```

The `graph` and `backlink` plugins are load-bearing: the graph view is how humans inspect
the wiki's structure, and backlinks are how provenance flows backward from a source to
the pages citing it.

### 7. Register the project

Registration means making the project discoverable and confirming it is openable.

First, verify the root is a valid wiki project: it must contain `schema.md` and a `wiki/`
directory. If either is missing, the project will not be recognized as valid — go back
and create it.

Then register the project: record the absolute project root path in the session and
confirm to the user that the structure validates. Once the root validates,
registration is complete.

In repair mode, registration is already done.

## Template Defaults

The five templates differ in which page types they emphasize and how they expect content
to accumulate. Use these defaults to guide the user and to frame the first ingest:

- **Research** — centers on `source`, `concept`, and `synthesis` pages plus a living
  `thesis` page that evolves as evidence accumulates. Sources use the `author-year-slug`
  filename (e.g. `wei-2022-chain-of-thought.md`). `purpose.md` captures a falsifiable
  research question, the working hypothesis, sub-questions, scope, and success criteria.
  Best when the goal is to build toward a defended conclusion.
- **Reading** — centers on `entity` (characters) and `concept` (themes) pages, written
  chapter-by-chapter. Chapter pages use `ch-NN-slug.md`. `purpose.md` captures book
  details, themes to track, and questions going in. Best for a single book or corpus
  read closely over time.
- **Personal Growth** — centers on `entity` (self, people) and `query` pages, driven by
  dated journal and reflection entries. Goals and habits carry status and progress
  frontmatter. `purpose.md` captures focus areas, current goals, active habits, and a
  review cadence. Best for self-improvement tracking.
- **Business** — centers on `entity` (stakeholders), `synthesis`, and `comparison`
  pages, fed by meeting transcripts and decision records. Meetings use
  `YYYY-MM-DD-slug.md`; decisions use `NNN-slug.md` (ADR-style). `purpose.md` captures
  objectives, key projects, stakeholders, and open decisions. Best for team knowledge.
- **General** — balanced, no extra directories. All seven base page types are equally
  available. `purpose.md` is a minimal goal/questions/scope/thesis skeleton. Best when
  the use case is unknown or genuinely general-purpose.

## After Setup

Once the seven steps complete, the project is structurally valid but empty of content.
Do not begin ingesting within this skill — hand off cleanly:

1. Tell the user the project is initialized, naming the absolute root path, the template
   applied, and the output language recorded.
2. Direct them to `llm-wiki-ingest` to add the first source documents. That skill reads
   `purpose.md` on every ingest (per `llm-wiki-core`), so the template's pre-filled
   intent immediately steers what gets emphasized.
3. If provider credentials were not configured during setup, mention that the first
   ingest will prompt for them — do not leave the user surprised by a credential prompt
   mid-workflow.

## Conventions

Every rule applied above — the three-layer architecture, the page-type and naming
contract, the frontmatter fields, the wikilink normalization, the `index.md` / `log.md` /
`overview.md` formats, the `config.json` schema, and the content-trust boundary — is
defined authoritatively in `llm-wiki-core` and `references/conventions.md`. This skill
cites those rather than restating them. When a structural decision is not covered by the
steps above, defer to `llm-wiki-core` before improvising.
