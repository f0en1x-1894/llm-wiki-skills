# lint-thresholds reference

Exact specification of the scoring thresholds and rules the `llm-wiki-lint`
skill uses to suggest fixes. This file is the source of truth for every
constant; `llm-wiki-lint/scripts/lint_score.py` ports `src/lib/lint.ts`.
When a threshold appears in code, it appears here verbatim — do not restate a
rounded or paraphrased value elsewhere. The port is faithful to the TS source:
`stringSimilarity` (broken links) and `suggestRelatedPage` (related pages) are
replicated exactly, including the Levenshtein fallback.

## Constants (verbatim)

| Constant | Value | Purpose |
|---|---|---|
| `BROKEN_LINK_SUGGESTION_MIN_SCORE` | `0.74` | Minimum score for a candidate to be suggested as a broken-link replacement. |
| `RELATED_PAGE_SUGGESTION_MIN_SCORE` | `0.08` | Minimum score for a page pair to be suggested as a cross-reference (orphan rescue, dead-end outgoing link, enrichment). |
| `SAME_FOLDER_SCORE_BONUS` | `0.08` | Added to the related-page cosine score when the candidate and the source page share a top-level `wiki/` folder. Applied **only** in related-page scoring, never in broken-link scoring. |
| `SINGLE_CJK_TOKEN_WEIGHT` | `0.35` | Weight applied to a single-character CJK token in related-page overlap sums (instead of `1.0`). |
| `SUGGESTION_TOKEN_WINDOW` | `4000` | Number of leading body characters tokenized per page when building suggestion tokens. |
| `SAME_BASENAME_SCORE` | `0.96` | Score returned when the normalized basenames match but the full normalized strings differ. |
| `CONTAINS_TARGET_SCORE` | `0.82` | Score returned when one side's normalized form is a substring of the other. |

All seven constants are defined in `src/lib/lint.ts:20-26`; `lint_score.py`
mirrors them verbatim. `SUGGESTION_TOKEN_WINDOW` governs how much of each page's
body feeds the related-page token sets; it is a character count, not a token
count.

## CLI

```bash
python llm-wiki-lint/scripts/lint_score.py --target <broken-target> \
  --candidates-file <candidates.json>
```

- `--target` (required) — the broken wikilink target text, exactly as it appears
  inside `[[...]]` (e.g. `kv-cache`, `Transformer`, `猫`).
- `--candidates-file` (required) — path to a JSON file containing the candidate
  pages (see "Candidate JSON shape" below).
- Output (stdout): a JSON array of suggestions, sorted by descending score,
  containing only candidates whose score is `>= 0.74`. Each element is
  `{"slug", "shortName", "title", "path", "score", "reasons"}` where `reasons`
  lists the signal that fired (e.g. `["exact match"]`, `["same basename"]`,
  `["contains target"]`, `["levenshtein similarity"]`).

The CLI runs only the broken-link scorer. The related-page scorer (threshold
`0.08`) is exposed as `score_related(...)` in the module; apply it with the
model described below under "Related-page scoring".

## Candidate JSON shape

`candidates.json` is a JSON array of objects. The fields are:

```json
[
  {"slug": "concepts/kv-cache", "shortName": "concepts/kv-cache", "title": "KV Cache", "path": "wiki/concepts/kv-cache.md", "folder": "concepts"}
]
```

- `slug` — the page slug (path relative to `wiki/`, minus `.md`), e.g.
  `concepts/kv-cache` or just `kv-cache`.
- `shortName` — the page's path relative to `wiki/` (the upstream `PageData.shortName`).
  Considered alongside `slug` and `title` for every broken-link check; defaults
  to empty when omitted.
- `title` — the page's human-readable title (from frontmatter `title:` or the
  first `#` heading).
- `path` — absolute or project-relative path to the candidate's `.md` file.
- `folder` — the candidate's top-level `wiki/` subdirectory (e.g. `entities`,
  `concepts`, `sources`). Used only by the related-page scorer's same-folder
  bonus; ignored by the broken-link scorer.

The upstream `suggestBrokenTarget` (lint.ts:194-205) takes `Math.max` over
`stringSimilarity(target, slug)`, `stringSimilarity(target, shortName)`, and
`stringSimilarity(target, title)`. `lint_score.py` does the same, so a candidate
matching on any one of the three fields is scored on that field. Build the
candidates file from every wiki page except the one that owns the broken link (a
page must not be suggested as its own replacement).

## Broken-link scoring

Implemented as `score_broken_link(target, candidate)` in `lint_score.py`,
faithfully porting `stringSimilarity` from `lint.ts:112-125`. Normalization
(`normalizeLinkTarget`, lint.ts:57-63): replace backslashes with forward slashes,
drop a leading `wiki/`, drop a trailing `.md`, trim, lowercase. (No
underscore→dash substitution — the TS does not do this.) The basename is the
last `/`-segment (`getFileName`).

The scorer evaluates, in order, returning at the first tier that matches. The
score is taken as the max across `slug`, `shortName`, and `title`:

1. **Exact match (`1.0`).** If the normalized target equals the candidate's
   normalized field, return `1.0` (`left === right`).
2. **Same basename (`0.96`).** If the normalized basenames match but the full
   strings differ, return `0.96` with reason `["same basename"]`.
3. **Containment (`0.82`).** If one side's normalized form is a substring of the
   other, return `0.82` with reason `["contains target"]`.
4. **Short-base guard (`0.0`).** If either basename is shorter than 5 characters,
   return `0.0` (short strings produce noisy Levenshtein ratios).
5. **Levenshtein similarity.** Otherwise return
   `1 - levenshtein(leftBase, rightBase) / max(maxLen, 1)` with reason
   `["levenshtein similarity"]`, where `levenshtein` is the standard DP edit
   distance (lint.ts:91-110).

The score is **bounded to `[0, 1]`**: every tier returns a value in that range
(exact `1.0`, the two constants `0.96`/`0.82`, the guard `0.0`, and the
Levenshtein ratio `1 - d/maxLen ∈ [0, 1]`). No same-folder bonus is applied
here — `stringSimilarity` has none in the TS — so an exact match with a matching
folder scores `1.0`, never `1.08`.

`suggest_fixes` keeps every candidate whose final score is `>= 0.74` and sorts
the survivors by descending score.

## Related-page scoring

Implemented as `score_related(node_text, candidate_text, threshold=0.08,
node_folder="", candidate_folder="")` in `lint_score.py`, porting the per-pair
score from `suggestRelatedPage` in `lint.ts:207-232`. Used by phases 1 (orphan
rescue), 3 (dead-end outgoing link), and 5 (cross-reference enrichment).

Tokenization (`tokenizeForSuggestion`, lint.ts:78-89): NFKC-normalize, lowercase,
extract letter/number runs. Keep every token of length `>= 2`. For any token
containing a CJK character (range `㐀–鿿`, U+3400–U+9FFF), also add each
individual character as its own token. The token set for a page is built from
`` `${title}\n${slugName}\n${content.slice(0, 4000)}` `` — title, slug, and the
first `4000` characters of body (the `SUGGESTION_TOKEN_WINDOW`).

Overlap and score:

```
overlap = 0
for token in page.tokens:
    if token in candidate.tokens:
        overlap += 0.35 if (len(token) == 1 and CJK) else 1.0   # single-CJK char → 0.35

folderBonus = 0.08 if node_folder == candidate_folder else 0
score = overlap / sqrt(max(1, page.tokens.size) * max(1, candidate.tokens.size)) + folderBonus
```

The denominator is the geometric mean of the two pages' token counts — **not**
a union. This rewards pages that share a large fraction of their (bounded)
vocabulary. A pair is a suggested cross-reference when `score >= 0.08`
(`RELATED_PAGE_SUGGESTION_MIN_SCORE`) and the two pages are not already linked.
The `+0.08` same-folder bonus applies, using each page's top-level `wiki/`
folder (the segment before the first `/`).

## Worked examples

**Exact match.** Target `kv-cache`, candidate
`{"slug": "kv-cache", "title": "KV Cache"}`. Normalized target `kv-cache`
equals normalized slug `kv-cache` → score `1.0`, reason `["exact match"]`.

**Same basename.** Target `concepts/kv-cache`, candidate
`{"slug": "entities/kv-cache", "title": "KV Cache"}`. Basenames both `kv-cache`
but full strings differ → score `0.96`, reason `["same basename"]`.

**Containment.** Target `attention`, candidate
`{"slug": "attention-mechanism", "title": "Attention Mechanism"}`. Normalized
target `attention` is a substring of slug `attention-mechanism` → score `0.82`,
reason `["contains target"]`.

**Levenshtein fallback.** Target `kitten`, candidate
`{"slug": "sitting", "title": "Sitting"}`. Not equal, not same basename, not
contained, both basenames ≥ 5 chars. `levenshtein("kitten","sitting") = 3`,
`maxLen = 7` → `1 - 3/7 ≈ 0.5714`, reason `["levenshtein similarity"]`. Below
`0.74` → not suggested.

**Short-base guard.** Target `ab`, candidate `{"slug": "cd"}`. No exact/contains
match and basenames shorter than 5 chars → score `0.0`.

**Single-CJK weighting.** Target `猫` (one CJK character). Against a candidate
whose slug/title contains `猫`, the containment tier fires first → `0.82`. The
`0.35` weight only matters on the related-page scorer, where a single-character
CJK token contributes `0.35` to `overlap` rather than `1.0`, preventing one
common CJK character from inflating a weak match above threshold.

## Notes on the source

`lint_score.py` ports the scoring from `src/lib/lint.ts` faithfully. The TS
source applies the same-folder bonus only inside `suggestRelatedPage` (the
related-page scorer) and not inside `stringSimilarity` (the broken-link scorer);
the Python port matches this exactly — `score_broken_link` applies no folder
bonus, `score_related` does. The broken-link fallback uses Levenshtein distance
on basenames (lint.ts:91-125), and the related-page scorer uses cosine token
overlap (lint.ts:207-232). Treat the TS source as authoritative for the upstream
lint runner; `lint_score.py` is a faithful port used by the skill's CLI.
