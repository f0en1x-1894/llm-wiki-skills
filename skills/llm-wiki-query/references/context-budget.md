# Context Budget

The reference for how `llm-wiki-query` allocates the model's context window when
assembling a retrieval prompt. `SKILL.md` names the budget step; this file
defines the exact constants, the per-section formula, the allocation layout, and
the CLI. The script
`llm-wiki-query/scripts/context_budget.py` is the source of truth — its
constants and `compute_context_budget` logic are authoritative; the prose here
mirrors them exactly. It is a verbatim port of `src/lib/context-budget.ts`.

## Why a Budget

A retrieval prompt that fills the entire context window leaves no room for the
model to answer, and a single over-long page can crowd out every other page. The
allocator takes the model's `maxContextSize` (in **characters**, not tokens) and
computes four section budgets plus a per-page cap before any page is read. The
math is pure and requires no LLM call, so it runs at the start of every query.

## Constants

All values are character counts. The `_FRAC` / `_FRAC` constants are fractions
of `maxCtx`; the floor is an absolute character count.

| Constant | Value | Meaning |
|----------|-------|---------|
| `DEFAULT_MAX_CTX` | 204,800 | Fallback when `maxContextSize` is falsy (0, NaN, undefined, or non-positive). Keeps existing configs working when no model context size is configured. |
| `RESPONSE_RESERVE_FRAC` | 0.15 | Fraction held empty so the model has room to write its response. The prompt is never filled above `maxCtx - responseReserve`. |
| `INDEX_BUDGET_FRAC` | 0.05 | Fraction for the wiki index summary (`wiki/index.md`) — enough to list every page title without occupying serious budget. |
| `PAGE_BUDGET_FRAC` | 0.5 | Total fraction available for retrieved wiki page content. |
| `PER_PAGE_FRAC` | 0.3 | Per-page cap scales with `pageBudget` at this fraction, so long-context models allow longer individual pages. |
| `PER_PAGE_FLOOR` | 5,000 | Minimum per-page cap, so a small config still fits one short page. |

## Formula

Given `maxContextSize` (the model's context window in characters):

1. **`maxCtx`** — `maxContextSize` when it is a positive number, otherwise
   `DEFAULT_MAX_CTX` (204,800). This is the only input; everything below derives
   from it.
2. **`responseReserve`** — `floor(maxCtx * 0.15)`. A passive reservation: the
   pipeline does not pass `max_tokens` to the model with this value, it simply
   refuses to fill the prompt above `maxCtx - responseReserve`.
3. **`indexBudget`** — `floor(maxCtx * 0.05)`.
4. **`pageBudget`** — `floor(maxCtx * 0.5)`. Total characters available for
   retrieved page content across all cited pages.
5. **`maxPageSize`** — `min(pageBudget, max(5000, floor(pageBudget * 0.3)))`.

The per-page cap has three regimes, all enforced by the single `min`/`max`
expression:

- **Floor regime** — when `floor(pageBudget * 0.3) < 5000` (i.e. `pageBudget`
  under ~16,667), the cap is `5000`. A small config still fits one short page.
- **Capped-at-budget regime** — when `pageBudget < 5000` (tiny config), the
  outer `min(pageBudget, ...)` clamps the cap down to `pageBudget` itself, so a
  single page can never exceed the entire page budget. Without this clamp the
  5,000 floor would let one page be bigger than all available page budget, and
  that page would then be rejected entirely by the adder.
- **Scaled regime** — otherwise the cap is `floor(pageBudget * 0.3)`, scaling
  linearly with `pageBudget`. This replaces a legacy hard cap of 30,000
  characters that wasted budget on long-context models.

## Allocation Layout

The four enforced buckets and the headroom partition `maxCtx` as follows (from
the authoritative `src/lib/context-budget.ts` comment):

```
┌─────────────────────────────────────────────────────┐
│              maxCtx (100%)                           │
├──────┬───────────────┬──────────────────┬───────────┤
│ idx  │   pages       │  history + sys   │  resp     │
│  5%  │    50%        │    ~30%          │   15%     │
└──────┴───────────────┴──────────────────┴───────────┘
```

- **index 5%** — the `wiki/index.md` summary.
- **pages 50%** — retrieved page content (the enforced `pageBudget`); this is
  the dominant content bucket.
- **history + system ~30%** — headroom, not enforced as a single budget. The
  system prompt (purpose, language rules, citation format, index) is roughly
  fixed-size, and conversation history is gated by message count rather than
  bytes. The leftover provides flexible headroom that pages may grow into in
  practice, but no hard fraction is returned for it.
- **response 15%** — the passive response reserve.

The three returned fractions (0.05 / 0.5 / 0.15) sum to 0.70; the remaining
~0.30 is the unenforced history-and-system headroom. Intent: pages get the
largest enforced share, the response always has room, the index is cheap, and
the rest is flexible.

## Worked Example

With the default `maxCtx = 204,800`:

| Budget | Computation | Value |
|--------|-------------|-------|
| `responseReserve` | `floor(204800 * 0.15)` | 30,720 |
| `indexBudget` | `floor(204800 * 0.05)` | 10,240 |
| `pageBudget` | `floor(204800 * 0.5)` | 102,400 |
| `maxPageSize` | `min(102400, max(5000, floor(102400 * 0.3)))` = `min(102400, 30720)` | 30,720 |

So at the default config, each cited page is capped at 30,720 characters, the
combined page content at 102,400, the index at 10,240, and 30,720 characters are
reserved for the response. The prompt is filled only up to
`204800 - 30720 = 174,080`.

## CLI

```
python llm-wiki-query/scripts/context_budget.py --max-ctx <n>
```

`--max-ctx` is an optional integer — the model's `maxContextSize` in characters.
When omitted or non-positive, the script uses `DEFAULT_MAX_CTX` (204,800). The
script prints the budget JSON on stdout and exits 0:

```json
{
  "maxCtx": 204800,
  "responseReserve": 30720,
  "indexBudget": 10240,
  "pageBudget": 102400,
  "maxPageSize": 30720
}
```

Run this once at the start of step 4 (budget allocation) before assembling any
page content. The `pageBudget` and `maxPageSize` values drive step 5's ordering
and truncation; `responseReserve` is the hard fill ceiling.
