# community reference

Exact specification of Louvain community detection and cohesion scoring as
implemented by `llm-wiki-graph/scripts/communities.py`. This file is the
source of truth for the cohesion formula, the sparse threshold, the 12-color
palette, and the bridge-node definition.

## CLI

```bash
python llm-wiki-graph/scripts/communities.py --graph-file <g.json>
```

- `--graph-file` — path to a JSON graph of shape `{ "nodes": [...], "edges": [...] }`.
- Output (stdout, one JSON object):

```json
{
  "communities": [
    { "id": 0, "members": ["..."], "cohesion": 0.0, "sparse": false, "paletteIndex": 0 }
  ],
  "assignment": { "node-id": 0 },
  "palette": ["#5B8FF9", "..."]
}
```

The script builds an undirected `networkx.Graph`, adds every node by `id`, adds
every edge with its `weight` (default `1.0`), then runs
`nx.community.louvain_communities(g, weight="weight", seed=42)`. The seed makes
output stable across runs on the same graph.

## Cohesion formula

For a community with `k` members:

```
internal = number of edges with both endpoints inside the community
possible = k * (k - 1) / 2     when k > 1
possible = 0                   when k < 2
cohesion = internal / possible  when possible > 0
cohesion = 0.0                  when possible == 0
```

`possible` is the count of distinct undirected edges a complete graph on `k`
nodes could have. Cohesion is the fraction of those edges that actually exist —
the internal edge density. It ranges from `0.0` (no internal edges) to `1.0`
(fully connected clique). A singleton or 2-node community with no internal edge
scores `0.0`; a 2-node community with its one edge scores `1.0`.

Output is rounded to 4 decimal places.

## Sparse threshold

A community is flagged `sparse` when **both** conditions hold:

```
cohesion < 0.15
k >= 3
```

The size floor excludes tiny communities where low cohesion is structural and
uninteresting (a 2-node community can only be `0.0` or `1.0`). A 5-member
community with only 1 internal edge has `cohesion = 1/10 = 0.1`, which is sparse;
the same 5 members with 3 internal edges has `0.3` and is not. Sparse clusters
are surfaced as knowledge gaps by `insights.py` and become Deep Research /
cleanup targets.

## Palette (12 colors)

```python
PALETTE = [
    "#5B8FF9",  # 0  blue
    "#5AD8A6",  # 1  green
    "#5D7092",  # 2  slate
    "#F6BD16",  # 3  yellow
    "#E86452",  # 4  red
    "#6DC8EC",  # 5  cyan
    "#945FB9",  # 6  purple
    "#FF9845",  # 7  orange
    "#1E9493",  # 8  teal
    "#FF99C3",  # 9  pink
    "#94694F",  # 10 brown
    "#5E6D2C",  # 11 olive
]
```

Each community is assigned `paletteIndex = community_id % 12`. Graphs with more
than 12 communities cycle through the palette — community 12 reuses index 0.
Community ids are reassigned sequentially from 0 after sorting by member count
descending, so the largest community is always palette index 0 (blue).

## Bridge nodes

A **bridge node** is a node whose neighbors span **>= 3 distinct communities**.
Concretely: collect the community id of every neighbor (union of `outLinks` and
`inLinks`); if the set of distinct community ids among those neighbors has size
`>= 3`, the node is a bridge.

Bridges are load-bearing — removing one can split the graph across community
boundaries. They are surfaced as a knowledge-gap type by `insights.py` (with the
suggestion *Review this bridge node*) even when their own community is dense,
because their failure mode is structural fragmentation, not sparsity.

The bridge computation lives in `insights.py`, not `communities.py`, because it
requires the community `assignment` that this script produces. The definition is
documented here alongside cohesion because it is a community-structure concept.

## Structural nodes

The three structural navigation pages — `index`, `log`, `overview` — are
**included** in community detection. They are real nodes with real links (every
page links back to `index`; `overview` links to top concepts), so excluding them
would distort cohesion and community boundaries. They participate fully in
Louvain and receive a community assignment like any other node.

They are excluded only from the **insights** step: `insights.py` skips any edge
touching a structural node when scoring surprising connections, and skips
structural nodes when detecting isolated-node gaps. This prevents the navigation
hubs — which link to everything — from dominating the surprising-connections
list. Community detection itself is unaffected.

## Determinism

Louvain uses `seed=42`. On the same graph the community partition is stable
across runs; bumping `dataVersion` and rebuilding the graph is what invalidates
results. Communities are sorted by member count descending and renumbered from
0 before output, so community ids are stable for as long as the membership
ranking is.

## Graph schema consumed

`communities.py` reads:

- `nodes` — list of objects with at least `id`. (Additional fields like `type`,
  `sources`, `outLinks`, `inLinks` are ignored by this script but are needed by
  `relevance.py` and `insights.py` on the same file.)
- `edges` — list of `{ "source", "target", "weight" }`. `weight` defaults to
  `1.0` when absent.

The output `assignment` map (node id to community id) is intended to be merged
back into each node as a `community` field, and the `communities` array attached
to the graph, before `insights.py` runs.
