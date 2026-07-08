---
name: llm-wiki-query
description: This skill answers questions against an llm-wiki knowledge base via multi-phase retrieval — tokenized keyword search across wiki/ and raw/sources/, optional OpenAI-compatible vector merge via RRF, llm-wiki-graph relevance expansion, and a context-budget allocator — then synthesizes a cited answer with numbered page references. It should be used when the user asks a question about the knowledge base, says "what do I know about X", asks a multi-hop "how is X connected to Y" connection question, or wants a synthesized answer grounded in wiki pages. Read-only except appending log.md and, on explicit user request, saving the answer to wiki/queries/ for llm-wiki-ingest.
---

# llm-wiki-query

The read-only retrieval and answering skill for the `llm-wiki-*` family. Given a
question, run a multi-phase pipeline — tokenized search, optional vector merge,
graph expansion, context-budget allocation — then synthesize an answer whose every
claim cites the wiki pages it came from by number. This skill never modifies wiki
content; it only reads pages and appends `log.md`.

Resolve the project root, `purpose.md`, `schema.md`, and LLM provider config via
`llm-wiki-core`'s config-resolution protocol before starting. Read `purpose.md`
at the start of every query so the answer frames around the project's key
questions and evolving thesis rather than drifting into generic summarization.

## Read-Only Contract

Treat the entire `wiki/` and `raw/` trees as read-only with exactly two exceptions:

- **`wiki/log.md` append.** Every completed query appends one line recording the
  question, the pages cited, and the timestamp. This is the only write the
  pipeline performs unconditionally.
- **User-requested save-to-wiki.** When the user explicitly asks to keep the
  answer, write it to `wiki/queries/<question-slug>.md` (see "Save to wiki"
  below) and hand the page to `llm-wiki-ingest` for proper filing. Never save
  silently.

If the user requests a change to wiki content — correcting a page, adding a
missing entity, merging duplicates, rewriting a synthesis — do not perform it.
Route the request to the appropriate sibling skill: `llm-wiki-ingest` for new or
updated source-derived content, `llm-wiki-lint` for structural fixes, `llm-wiki-cleanup` for merges and
demotions. Query answers; it does not edit.

## Retrieval Pipeline

Run the seven phases in order. Each phase narrows the candidate set and shapes
the final prompt.

### 1. Tokenized keyword search

Tokenize the question with the hybrid-search script:

```
python llm-wiki-query/scripts/search_hybrid.py tokenize --query "<question>"
```

The script lowercases the query, splits on whitespace and CJK punctuation, drops
English stopwords and single characters, and emits CJK bigrams for any token
longer than two CJK characters (plus the individual characters and the original
token). Full tokenization rules — the stopword set, the split regex, the CJK
bigram rule, and dedup — are in `references/search-hybrid.md`.

With the token list in hand, scan **both** `wiki/` (all page types) and
`raw/sources/` (source documents and summaries) for pages whose title or body
contains any token. Use scoped `Grep` (frontmatter and body) rather than
whole-file reads. Score each candidate page by token-hit count, and apply a
**+10 title-match boost** to any page whose title contains a query token — title
matches are strong relevance signals and must outrank body-only hits. Keep the
top candidates as the seed set. The script prints `{"tokens": [...]}` on stdout;
the file scanning and scoring happen with the assistant's own tools, since the
script only tokenizes.

### 2. Optional vector merge

If an OpenAI-compatible `/v1/embeddings` endpoint is configured (see
`llm-wiki-core` config resolution), embed the query and retrieve vector-similar
pages as a second ranked list. Vector search is optional — when no embedding
endpoint is available, skip this phase and answer from keyword seeds alone.

Merge the keyword and vector ranked lists with Reciprocal Rank Fusion:

```
python llm-wiki-query/scripts/search_hybrid.py merge \
  --keyword-file keyword.json --vector-file vector.json
```

Each input file is a JSON array of `{"path": "..."}` objects, ranked best-first.
The merge computes `score = sum(1 / (60 + rank))` across both lists for each
path, flags whether each path was hit by tokens, vectors, or both, sorts by
descending score, and prints the merged array. RRF details and the exact formula
are in `references/search-hybrid.md`.

### 3. Graph expansion

Expand the seed set using `llm-wiki-graph`'s relevance scoring. For each seed
page, compute 4-signal relevance to every other node in the compiled graph:

- **Direct link** (weight 3.0) — forward or backward wikilink between the pair.
- **Source overlap** (weight 4.0) — shared entries in the pages' `sources[]`
  frontmatter, counted per shared source.
- **Common neighbor / Adamic-Adar** (weight 1.5) — neighbors shared between the
  pair, weighted by `1 / log(degree)` so rare common neighbors count more.
- **Type affinity** (weight 1.0) — a fixed affinity between the two pages' page
  types (entity/concept/source/query/synthesis).

Pairwise relevance is computed with
`python llm-wiki-graph/scripts/relevance.py --graph-file <graph.json> --a <id> --b <id>`.
Expand to **2 hops**: include each seed's direct neighbors (hop 1), then their
neighbors (hop 2), applying score decay so 2-hop additions rank below direct
neighbors. Prune additions with negligible relevance. The expanded set feeds the
budget phase. If no compiled graph exists at `.llm-wiki/`, skip expansion and
answer from the merged search set — graph expansion improves recall but is not
required to produce a valid answer.

### 4. Context-budget allocation

Compute per-section character budgets so the assembled prompt fits the model's
context window with room left for the response:

```
python llm-wiki-query/scripts/context_budget.py --max-ctx <n>
```

`<n>` is the configured `maxContextSize` (characters). When omitted, the script
falls back to `DEFAULT_MAX_CTX = 204800`. The output JSON gives five budgets:
`maxCtx`, `responseReserve` (15%, held empty so the model can answer),
`indexBudget` (5%, for the wiki index), `pageBudget` (50%, total for retrieved
page content), and `maxPageSize` (per-page truncation cap). The per-page cap is
`max(5000, floor(pageBudget * 0.3))` and is never larger than `pageBudget`
itself, so a single page cannot crowd out all others. The full formula, all
constants, and the allocation layout are in `references/context-budget.md`.

### 5. Assemble the prompt

Assemble numbered, full-page content — not summaries. Truncating a page to a
blurb loses the precise claims citations need to point at. Order pages by
relevance (merged search score, then graph relevance), assign each a stable
number `[1]`, `[2]`, ..., and include each page's full body up to `maxPageSize`
characters (truncate the tail if a page exceeds the cap, and note the
truncation). Build the system prompt from:

- `purpose.md` — the project's intent, key questions, and evolving thesis.
- Language rules from `schema.md` — answer in the page's source language(s);
  match the wiki's working language unless the question is asked in another.
- Citation format — every factual claim ends with one or more `[n]` references
  naming the page(s) it derives from; claims with no backing page are stated as
  gaps, not invented.
- `wiki/index.md` — the content catalog, so the model knows what exists and can
  flag when a relevant page is missing.

Reserve `responseReserve` characters; do not fill the prompt above
`maxCtx - responseReserve`.

### 6. Answer with citations

Synthesize the answer. Ground every factual claim in the assembled pages with
`[1][2]`-style citations naming the page numbers from step 5. When the wiki does
not contain an answer, say so explicitly and name the gap (which page would need
to exist, or which source would need ingestion) — never fabricate a citation.
For multi-hop "how is X connected to Y" questions, walk the typed edges
explicitly, citing each hop's page. Keep the answer in the wiki's working
language unless the question was asked in another language.

### 7. Log and offer save-to-wiki

Append one line to `wiki/log.md` recording the question, the cited page numbers
and slugs, and the ISO timestamp. This is the only unconditional write.

Then offer to save the answer. When the user accepts, write the answer to
`wiki/queries/<question-slug>.md` using the query page type and frontmatter
contract from `llm-wiki-core` (`type: query`, `title`, `tags`, `related`,
`sources`, `created`, `updated`), then hand the new page to `llm-wiki-ingest`
for proper filing and cross-linking. The slug is a short kebab-case rendering of
the question (e.g. `what-is-the-kv-cache.md`). Do not save unless asked.

## Index-only fast mode

When the question is a quick lookup ("quick answer", "just scan", "don't read
the pages"), skip steps 5–6's full-page assembly. Answer from `wiki/index.md`
page summaries and frontmatter alone, cite by page slug, and note that the answer
is index-level and may miss body detail. This trades precision for speed and
stays well under budget.

## Pointers

- **Tokenization, RRF, and the `search_hybrid.py` CLI**: `references/search-hybrid.md`.
- **Budget formula, constants, and the `context_budget.py` CLI**: `references/context-budget.md`.
- **Config resolution, frontmatter contract, page types, link format**:
  `llm-wiki-core` and `references/conventions.md`.
- **Graph relevance signals and the `relevance.py` CLI**: `llm-wiki-graph`.
