---
name: llm-wiki-graph
description: This skill builds a knowledge graph from an llm-wiki project's wikilinks and frontmatter sources, then runs three core operations over it — 4-signal pairwise relevance, Louvain community detection with cohesion scoring, and insight extraction surfacing surprising cross-community connections plus knowledge gaps. It should be used when the user wants to see the graph, find related pages, discover clusters or knowledge gaps, or when llm-wiki-query needs relevance expansion and llm-wiki-cleanup needs community structure. It emits JSON graph data plus a legend and click-highlight neighbor sets for an external renderer; it does not render the visualization itself.
---

# llm-wiki-graph

The graph skill for the `llm-wiki-*` family. It turns the `wiki/` tree into a
structured graph and computes three layers of analysis over it: pairwise
relevance between pages, community structure with cohesion, and insights that
surface surprising connections and knowledge gaps. Query uses relevance scores
to expand retrieval; cleanup uses communities and gaps to decide what to merge,
demote, or send to Deep Research. This skill emits data; a host renderer draws
it.

Resolve the project root, `purpose.md`, `schema.md`, and the wiki directory via
`llm-wiki-core`'s config-resolution protocol before starting. The graph is read
only against `wiki/`; no page is modified.

## Graph Construction (Build)

Construct the graph from every `*.md` page under `wiki/`. Each node carries the
fields the downstream scripts consume:

- **`id`** — page filename without the `.md` extension.
- **`title`** — frontmatter `title:`, else the first `#` heading, else the
  filename with hyphens turned to spaces.
- **`type`** — frontmatter `type:`, lowercased. Defaults to `other` when absent.
  Expected values: `entity`, `concept`, `source`, `query`, `synthesis`.
- **`sources[]`** — the frontmatter `sources:` list (YAML block or inline
  array). Drives the source-overlap relevance signal.
- **`outLinks[]` / `inLinks[]`** — resolved link targets and back-references.
- **`linkCount`** — `len(outLinks) + len(inLinks)`; the node's degree.

Edges arise from `[[wikilinks]]` in each page body. Resolve every link target
case- and separator-insensitively: lowercase both sides and treat spaces and
hyphens as interchangeable (`Foo Bar`, `foo-bar`, `foo bar` all match). Drop
self-links and unresolved targets. Deduplicate edges in both directions.

Shared `sources[]` between two nodes does **not** create a separate edge class.
Source overlap is computed on the fly as a relevance signal directly from the
`sources[]` arrays, so encoding it as an edge would double-count it inside the
direct-link signal. Keep the edge set purely wikilink-derived.

The resulting `graph.json` has the shape `{ "nodes": [...], "edges": [...],
"dataVersion": N }`, where each edge is `{ "source", "target", "weight" }`. All
three scripts take this file as input.

## 4-Signal Relevance

Score how relevant two pages are to each other by summing four independent
signals:

```bash
python llm-wiki-graph/scripts/relevance.py --graph-file <g.json> --a <id> --b <id>
```

The four signals and their weights:

| Signal | Weight | Computed from |
|---|---|---|
| Direct link | 3.0 | `(forward + backward) * 3.0` — forward if `b` in `a.outLinks`, backward if `a` in `b.outLinks` |
| Source overlap | 4.0 | `shared_sources * 4.0` — count of `sources[]` entries present in both nodes |
| Adamic-Adar (common neighbors) | 1.5 | `sum(1 / log(max(degree, 2))) * 1.5` over neighbors shared by `a` and `b`; `degree = len(outLinks) + len(inLinks)` |
| Type affinity | 1.0 | `TYPE_AFFINITY[a.type][b.type] * 1.0`; `0.5` when either type is unknown |

A bidirectional link therefore contributes `2 * 3.0 = 6.0` from the direct
signal alone. Same-node pairs return `0.0`. The full `TYPE_AFFINITY` matrix and
the Adamic-Adar derivation live in `references/graph-relevance.md`.

## Communities

Partition the graph with Louvain community detection and score each community's
internal cohesion:

```bash
python llm-wiki-graph/scripts/communities.py --graph-file <g.json>
```

The detector runs on an undirected, edge-weighted view of the graph (seed 42 for
stable output) and emits, per community: `id`, `members`, `cohesion`, `sparse`,
and `paletteIndex`, plus a global `assignment` map (node id to community id) and
the 12-color `palette`. Cohesion is `internal / possible`, where `possible =
k * (k - 1) / 2` for a community of `k` members (and `0` when `k < 2`). A
community is flagged `sparse` when `cohesion < 0.15` **and** `k >= 3`.

Structural pages — `index`, `log`, `overview` — are **included** in clustering,
not excluded. They are real navigation hubs and their community placement
matters. (They are excluded only from the insights step below.)

Communities are sorted by member count descending and renumbered from 0. The
palette cycles with `paletteIndex = community_id % 12`. See
`references/community.md` for the full palette list, the bridge-node definition,
and the cohesion edge cases.

## Insights

Surface non-obvious structure: surprising connections and knowledge gaps. The
input graph **must include communities** from the step above — merge the
`assignment` map into each node as its `community` field and attach the
`communities` array to the graph before running:

```bash
python llm-wiki-graph/scripts/insights.py --graph-file <g.json>
```

### Surprising connections

Every edge is scored; edges touching a structural node (`index`/`log`/`overview`)
are skipped. Points accumulate:

| Condition | Points | Reason label |
|---|---|---|
| Endpoints in different communities | +3 | crosses community boundary |
| Endpoints are different types **and** the type-pair is distant | +2 | connects `<type>` to `<type>` |
| Endpoints are different types (non-distant pair) | +1 | different types |
| One endpoint peripheral, the other a hub | +2 | peripheral node links to hub |
| Edge weight is low (`0 < w < 2`) | +1 | low-weight edge |

Distant type-pairs are: `source`↔`concept`, `source`↔`synthesis`, and
`query`↔`entity` (both directions). The peripheral↔hub signal fires when
`min(deg_a, deg_b) <= 2` **and** `max(deg_a, deg_b) >= max_degree * 0.5`, where
`max_degree` is the largest `linkCount` in the graph.

Only edges reaching a **threshold of `score >= 3`** are reported, sorted by
score descending, capped at the **top 5**. Each entry is dismissable — the host
may let the user hide a connection once reviewed.

### Knowledge gaps

Three gap types are detected, each paired with a Deep Research suggestion so the
host can offer to investigate. The total number of gaps is capped at **8**
(`detectKnowledgeGaps` limit), applied after all types are collected.

- **Isolated node** — any non-structural node with `linkCount <= 1` (excluding
  `overview`-type nodes and the `index`/`log` ids). All isolated nodes are
  collected into **one aggregate gap** whose `nodeIds` lists every isolated page
  (not one gap per node). Suggestion: add `[[wikilinks]]` or research to expand.
- **Sparse community** — any community flagged `sparse` by the step above.
  Suggestion: *Deep Research this sparse cluster*.
- **Bridge node** — a non-structural node whose neighbors span **>= 3 distinct
  communities**. Structural ids (`index`, `log`, `overview`) are excluded; the
  survivors are sorted by neighbor-community count descending and **capped at 3**.
  Suggestion: *Review this bridge node*.

Bridge nodes are load-bearing connectors; a bridge that collapses silently
fragments the graph, so they are flagged for review even when not sparse.

## Visualization Data

Emit, for an external renderer, three artifacts. This skill produces data only —
it does not draw the graph.

1. **JSON graph** — the `nodes`/`edges`/`communities` payload above, with
   `community` and `paletteIndex` on each node so the renderer can color by
   community.
2. **Legend** — two side-by-side summaries: type counts (how many `entity`,
   `concept`, `source`, `query`, `synthesis` nodes) and community counts (member
   count per community, with cohesion). Lets the user toggle the color axis
   between type and community.
3. **Click-highlight neighbor sets** — for each node, the set of neighbor ids
   (union of `outLinks` and `inLinks`) so the renderer can dim non-neighbors on
   click without recomputing.

Rendering — layout, physics, color application, interaction — is the host's job.
This skill hands over the data and stops.

## Sibling Integration

- **Consumes `llm-wiki-core`** for project config, the wiki directory, and the
  frontmatter/link-normalization contract.
- **Feeds `llm-wiki-query`** — relevance scores expand retrieval candidates and
  rank them; the query skill calls `relevance.py` for pairwise expansion.
- **Feeds `llm-wiki-cleanup`** — communities and gaps drive merge/demote/Deep
  Research decisions; sparse communities and isolated nodes are cleanup targets.
- Does not modify `wiki/`. All write actions implied by insights (filing a gap,
  promoting a bridge) are routed to `llm-wiki-ingest` or `llm-wiki-cleanup`.

## Operation Order

Run the three operations in order, since each consumes the prior output:

1. Build `graph.json` from `wiki/`.
2. `relevance.py` — score any pair (or all pairs) for query expansion.
3. `communities.py` — partition; merge `assignment` into nodes and attach
   `communities` to the graph.
4. `insights.py` — run over the community-annotated graph; hand surprising
   connections and gaps to the host.

The scripts are independent CLIs and can be re-run incrementally when the wiki
changes — bump `dataVersion` to invalidate caches upstream.
