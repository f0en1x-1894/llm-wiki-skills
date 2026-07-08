# graph-relevance reference

Exact specification of the 4-signal pairwise relevance model implemented by
`llm-wiki-graph/scripts/relevance.py`. This file is the source of truth
for the weights, the type-affinity matrix, and the Adamic-Adar derivation; the
script ports `src/lib/graph-relevance.ts::calculateRelevance`.

## CLI

```bash
python llm-wiki-graph/scripts/relevance.py --graph-file <g.json> --a <id> --b <id>
```

- `--graph-file` — path to a JSON graph of shape `{ "nodes": [...], "edges": [...], "dataVersion": N }`.
- `--a`, `--b` — node `id`s to compare. Both must exist in `nodes`.
- Output (stdout, one JSON object): `{ "score": <float> }`.

The script reads `nodes`/`outLinks`/`inLinks`/`sources`/`type` directly from
each node; it does not consult `edges`. Edges are only needed by the communities
and insights scripts.

## Signal weights

```
WEIGHTS = {
    "directLink":      3.0,
    "sourceOverlap":   4.0,
    "commonNeighbor":  1.5,   # Adamic-Adar
    "typeAffinity":    1.0,
}
```

The final score is the sum of all four signals:

```
score = direct + source_overlap + common_neighbor + type_affinity
```

A same-node pair (`a.id == b.id`) returns `0.0` before any signal is computed.

## Signal 1 — Direct link (weight 3.0)

```
forward  = 1 if b.id in a.outLinks else 0
backward = 1 if a.id in b.outLinks else 0
direct   = (forward + backward) * 3.0
```

A one-way link scores `3.0`; a bidirectional link scores `6.0`. The two
directions are independent — wikilinks are directed, so `a -> b` and `b -> a`
are checked separately against each node's `outLinks`.

## Signal 2 — Source overlap (weight 4.0)

```
shared_sources = count of s in b.sources where s in set(a.sources)
source_overlap = shared_sources * 4.0
```

`sources[]` is the frontmatter `sources:` list, parsed as a YAML block
(`  - file.pdf`) or inline array (`[a.pdf, b.pdf]`). Each shared source
contributes `4.0`. Two pages citing the same three sources score `12.0` from
this signal alone — source overlap is the heaviest single signal because shared
provenance is the strongest evidence that two pages describe the same subject.

## Signal 3 — Adamic-Adar / common neighbors (weight 1.5)

For each neighbor `n` that appears in **both** `a`'s and `b`'s neighbor sets:

```
degree(n) = len(n.outLinks) + len(n.inLinks)
contribution = 1 / log(max(degree(n), 2))
```

Summed over all common neighbors, then multiplied by `1.5`:

```
common_neighbor = ( sum over shared neighbors n of 1/log(max(degree(n), 2)) ) * 1.5
```

A neighbor is the union of `outLinks` and `inLinks` — direction is ignored for
this signal. The `max(degree, 2)` floor prevents division by `log(1) = 0` and
keeps degree-1 common neighbors from dominating (a degree-1 hub contributes
`1/log(2) ≈ 1.443`, while a degree-100 hub contributes `1/log(100) ≈ 0.217`).
Rarer common neighbors carry more weight, which is the Adamic-Adar intuition.

## Signal 4 — Type affinity (weight 1.0)

```
aff = TYPE_AFFINITY[a.type][b.type]   # 0.5 if either type is absent from the table
type_affinity = aff * 1.0
```

### Full TYPE_AFFINITY matrix

Rows are `a.type`, columns are `b.type`. Any type not present in the row map (or
either side not in the table at all) falls back to `0.5`.

| a \ b | entity | concept | source | query | synthesis |
|---|---|---|---|---|---|
| **entity** | 0.8 | 1.2 | 1.0 | 0.8 | 1.0 |
| **concept** | 1.2 | 0.8 | 1.0 | 1.0 | 1.2 |
| **source** | 1.0 | 1.0 | 0.5 | 0.8 | 1.0 |
| **query** | 0.8 | 1.0 | 0.8 | 0.5 | 1.0 |
| **synthesis** | 1.0 | 1.2 | 1.0 | 1.0 | 0.8 |

As code:

```python
TYPE_AFFINITY = {
    "entity":    {"concept": 1.2, "entity": 0.8, "source": 1.0, "synthesis": 1.0, "query": 0.8},
    "concept":   {"entity": 1.2, "concept": 0.8, "source": 1.0, "synthesis": 1.2, "query": 1.0},
    "source":    {"entity": 1.0, "concept": 1.0, "source": 0.5, "query": 0.8, "synthesis": 1.0},
    "query":     {"concept": 1.0, "entity": 0.8, "synthesis": 1.0, "source": 0.8, "query": 0.5},
    "synthesis": {"concept": 1.2, "entity": 1.0, "source": 1.0, "query": 1.0, "synthesis": 0.8},
}
```

Design notes:

- `entity`↔`concept` is the highest cross-type affinity (`1.2` both directions) —
  an entity page and the concept page that defines it are tightly coupled.
- `concept`↔`synthesis` is also `1.2` — syntheses pull concepts together.
- Same-type pairs cluster at `0.8` (`entity`/`entity`, `concept`/`concept`) or
  `0.5` (`source`/`source`, `query`/`query`) — two source summaries or two
  query answers about the same thing are weakly related unless they share links
  or sources.
- Unknown types (anything outside the five above, including the default `other`)
  get `0.5`.

## Worked example

Two `concept` pages with a bidirectional link, one shared source, and one
common neighbor of degree 4:

```
direct           = (1 + 1) * 3.0 = 6.0
source_overlap   = 1 * 4.0       = 4.0
common_neighbor  = (1/log(4)) * 1.5 ≈ 1.082
type_affinity    = 0.8 * 1.0     = 0.8
score            ≈ 11.882
```

## Notes on the graph schema

`relevance.py` only touches `nodes`. Each node must carry:

- `id` (string)
- `type` (string; one of the five above, or anything else for the `0.5` fallback)
- `sources` (list of strings; may be empty)
- `outLinks` (list of node ids)
- `inLinks` (list of node ids)

`edges` and `dataVersion` are ignored by this script. The host builds this graph
by walking `wiki/*.md`, parsing frontmatter for `title`/`type`/`sources`, and
resolving `[[wikilinks]]` case- and separator-insensitively into `outLinks`/
`inLinks`.
