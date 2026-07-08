# Search Hybrid

The reference for how `llm-wiki-query` tokenizes a question and merges keyword
and vector result lists. `SKILL.md` names the search and merge steps; this file
defines the tokenization rules, the stopword set, the CJK bigram rule, the title
boost, the Reciprocal Rank Fusion formula, and the CLI. The script
`llm-wiki-query/scripts/search_hybrid.py` is the source of truth — its
`STOP_WORDS`, `tokenize_query`, and `rrf_merge` are authoritative; the prose here
mirrors them exactly. It is a verbatim port of `src/lib/search.ts`.

The script has two subcommands: `tokenize` (produce the token list for a query)
and `merge` (RRF-fuse two ranked result lists). It does **not** scan the
filesystem — tokenization and merge are pure; the actual matching of tokens
against `wiki/` and `raw/sources/` is done with the assistant's scoped retrieval
tools (Grep/Read), and the title boost is applied during that scoring.

## Tokenization

`tokenize_query(query)` turns a natural-language question into a deduplicated
list of query tokens. The steps:

1. **Lowercase** the entire query.
2. **Split** on the regex `[\s,，。！？、；：""''（）()\-_/\\·~～…]+` — whitespace
   plus a broad set of Latin and CJK punctuation: commas (`,` `，`), periods
   (`。`), exclamation/question marks (`！` `？` `、` `；` `：`), fullwidth and
   ASCII quotes (`""` `''`), parentheses (`（）` `()`), hyphens, slashes, and a
   handful of separator glyphs (`·` `~` `～` `…`).
3. **Filter** to tokens longer than one character (`len(t) > 1`) and not in the
   stopword set (below). Single characters and stopwords are dropped at this
   stage.
4. **CJK bigram expansion** — for each surviving token that contains a CJK
   character (`[一-鿿㐀-䶿]`, i.e. CJK Unified Ideographs blocks) **and** is
   longer than two characters, generate overlapping character bigrams
   (`chars[i] + chars[i+1]` for each adjacent pair), then append each individual
   CJK character that is not itself a stopword, then append the original token
   whole. Tokens without CJK, or CJK tokens of length ≤ 2, pass through
   unchanged.
5. **Dedup** — preserve first-seen order, dropping later duplicates. The output
   is an ordered list of unique tokens.

The CJK bigram rule exists because most CJK words are two characters and
whitespace does not separate CJK words; bigrams match substrings of compound
terms even when the page does not contain the exact multi-character token. The
individual characters are also emitted so a page containing one character of a
compound still scores.

### Stopword set

These tokens are dropped during step 3 (and individual CJK characters in this
set are skipped during step 4's character emission). The set is small and
intentionally bilingual:

```
的  是  了  什么  在  有  和  与  对  从
the  is  a  an  what  how  are  was  were
do  does  did  be  been  being  have  has  had
it  its  in  on  at  to  for  of  with  by
this  that  these  those
```

The first row is CJK function words; the rest are common English function words.
Neither set is meant to be exhaustive — just dense enough to stop high-frequency
glue tokens from dominating the hit count.

## Keyword Scoring and the Title Boost

Once tokens are produced, scan `wiki/` (all page types) and `raw/sources/` for
pages whose title or body contains any token. Score each candidate by the number
of token hits in its body. Apply a **+10 title-match boost** to any page whose
title contains at least one query token — title matches are a strong relevance
signal and must rank a page above body-only hits with comparable body counts.
Rank candidates by descending score; the top of this ranking is the keyword
result list.

The `+10` boost is applied by the assistant during scoring; it is not inside the
`search_hybrid.py` script (which only tokenizes and merges). The boost value is
large relative to typical body hit counts so that a single title hit decisively
promotes a page.

## Reciprocal Rank Fusion

`rrf_merge(keyword_results, vector_results, k=60)` fuses two ranked lists into
one. Each input list is a JSON array of objects with at least a `path` field,
ordered best-first (rank 0 is the top result). For each result:

```
score(path) = sum over both lists of  1 / (k + rank)
```

where `k = 60`. A path appearing in both lists accumulates contributions from
both; a path in only one list gets a single contribution. The constant `k`
damps the advantage of the top ranks so a high-ranked result in one list cannot
overwhelm agreement in both lists — a page ranked #3 in both lists outscores a
page ranked #1 in only one.

Each output entry records the fused `score` (rounded to 6 decimals) and two
boolean flags:

- `tokenHits` — `true` if the path appeared in the keyword list.
- `vectorHits` — `true` if the path appeared in the vector list.

Output is sorted by descending `score`. Paths hit by both modalities naturally
rise to the top because their two `1/(60+rank)` terms sum.

## Vector Merge Behavior

Vector search is optional. When an OpenAI-compatible `/v1/embeddings` endpoint
is configured (see `llm-wiki-core` config resolution), embed the query and
retrieve the top vector-similar pages as a second ranked list. When no endpoint
is configured, skip the merge entirely and answer from the keyword list alone.

The merge is symmetric and degrades gracefully:

- **Both lists present** — full RRF fusion; pages hit by both rank highest.
- **Vector list empty** — the merge returns the keyword list unchanged (each
  path gets only its keyword contribution).
- **Keyword list empty** — the merge returns the vector list unchanged.
- **Neither list** — empty output; the query yields no candidates and the
  answer must report the gap.

The script does not perform the embedding call itself; it consumes two
already-ranked JSON files. Producing the vector list (embedding the query and
ranking pages by cosine similarity against stored page embeddings) is the
caller's responsibility.

## CLI

### tokenize

```
python llm-wiki-query/scripts/search_hybrid.py tokenize --query "<question>"
```

`--query` is required. Prints a JSON object on stdout and exits 0:

```json
{ "tokens": ["what", "kv", "cache", "kv-cache", ...] }
```

The token list is deduplicated and first-seen-ordered. Feed it to the keyword
scanning step.

### merge

```
python llm-wiki-query/scripts/search_hybrid.py merge \
  --keyword-file keyword.json --vector-file vector.json
```

Both `--keyword-file` and `--vector-file` are required. Each file is a JSON
array of objects with a `path` field, ranked best-first. Prints the fused JSON
array on stdout and exits 0:

```json
[
  { "path": "wiki/concepts/kv-cache.md", "score": 0.032787,
    "tokenHits": true, "vectorHits": true },
  { "path": "wiki/entities/attention.md", "score": 0.016393,
    "tokenHits": true, "vectorHits": false }
]
```

Run `tokenize` in step 1 of the pipeline and `merge` in step 2 (only when vector
results are available).
