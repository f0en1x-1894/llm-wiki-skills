# Parse Format Reference

The authoritative reference for per-format parsing and MinerU integration.
`SKILL.md` summarizes the dispatch; this file defines the library, method, and
fallback policy for each Type, plus the full MinerU model. When the SKILL needs a
parsing rule, it points here rather than restating it.

## Per-Format Library and Method

| Type | Library | Method |
|------|---------|--------|
| PDF (local default) | `pdfplumber` (pdfminer.six) | Page-by-page text extraction; tables extracted as markdown tables; selectable text and simple tables. Never uploads. |
| PDF (optional MinerU) | MinerU MCP / CLI / SDK | High-fidelity parse for tables, formulas, dense layouts. See MinerU sections below. |
| DOCX | `python-docx` | Walk body XML; headings to `#` levels; bold/italic inline; bullet/numbered lists with nesting; tables to markdown. Reads `.docx` ZIP/XML directly. |
| PPTX | `python-pptx` | Slide-by-slide; per-slide heading from title; body text frames, bullet lists, speaker notes; note embedded image positions for `llm-wiki-vision`. |
| XLSX | `openpyxl` | Per-sheet markdown table; preserve cell types (dates, numbers, formulas, text); multi-sheet to multiple sections. |
| XLS / ODS | `calamine` | Faster, broader format coverage including legacy `.xls` and `.ods`; same per-sheet table rendering as XLSX. |
| Images | native preview | Read the image for preview; hand off extraction/captioning to `llm-wiki-vision`. No OCR in this skill. |
| Web clips | `WebFetch` / `defuddle` | `WebFetch` for already-markdown URLs; `defuddle` strips clutter from HTML pages and returns clean markdown. Hand markdown to ingest. |

Install missing libraries with `pip install pdfplumber python-docx python-pptx
openpyxl`. `calamine` is the Python binding `python-calamine` (`pip install
python-calamine`) when broader format coverage is needed. MinerU is optional and
installed separately per its ecosystem docs.

## MinerU Integration

MinerU is the optional high-fidelity PDF and cloud parser. Per the MinerU ecosystem,
it offers two API modes and several agent-facing integration paths. Use these rather
than reimplementing parsing.

### Two API modes

| | Precision Extract API | Quick Parse API (agent-oriented) |
|---|---|---|
| Auth | token required | none (IP rate-limited) |
| Models | `pipeline` (default) / `vlm` (recommended) / `MinerU-HTML` | fixed lightweight pipeline |
| File size | up to 200 MB | up to 10 MB |
| Pages | up to 200 | up to 20 |
| Batch | yes (up to 200 files) | no (single file) |
| Output | Markdown, JSON, Zip; optional DOCX/HTML/LaTeX | Markdown only |

**Quick Parse** is the zero-token preview path: small files, no auth, markdown only.
**Precision Extract** is the high-fidelity path: token required, larger files,
batches, multiple output formats, and model selection including `vlm` for tables and
formulas.

### Agent-facing integration paths (prefer these)

Each path is a thin wrapper over the same Open API. Prefer them in the order below;
each fallback is chosen only when the prior is unavailable.

- **MCP server** (`mcp/`, Python) — for MCP-compatible clients (Claude Desktop/Code,
  Cursor, Windsurf). Cleanest fit for an agent skill: call the MinerU MCP tool to
  parse a file, get back markdown plus extracted images, feed them to
  `llm-wiki-ingest`. Recommended default.
- **AI agent skills** (`skills/`) — natural-language skills for OpenClaw / ZeroClaw /
  Claude Code. The ecosystem ships a Claude-Code-compatible skill; prefer adapting or
  reusing it over authoring parsing logic.
- **CLI** (`cli/`, `mineru-open-api`) — `flash-extract <file>` (no token, up to
  10 MB / 20 pages) or `auth` then `extract <file> [-o dir] [-f docx,latex,html]`.
  Good for shell-out from the agent when MCP/skill is absent; supports batch
  (`extract *.pdf`, `--list filelist.txt`) and web crawl (`crawl <url>`).
- **SDK** (`sdk/{python,go,typescript}`) — `mineru-open-sdk`; `client.flash_extract()`
  (no token) or `client.extract()` with options (`model=vlm`, `language`, `pages`,
  `extra_formats`, `poll_timeout`). Use when embedding in a script.
- **RAG loaders** (`langchain_mineru/`, `llama-index-readers-mineru/`) — flash
  (zero-token) vs precision (OCR/tables/formulas) modes. Relevant when the wider
  stack already uses LangChain or LlamaIndex.
- **Web app** — `https://mineru.net/OpenSourceTools/Extractor` (no install, manual;
  not for automation).

### Local files and uploads (all paths)

Every integration path above accepts **local file paths** as well as URLs - a
local source is never a dead end. The path string is the only input MCP and the
SDK take; they do not carry binary blobs, so the file must exist on disk first
(sources already live under `raw/`, so this is natural). Given a local path, the
client uploads it to mineru.net via a two-step pre-signed-URL flow: request an
upload URL from the API, then HTTP `PUT` the file bytes to it. The content
therefore leaves the machine exactly as a URL submission would - the
sensitive-document rule below applies to local files too, not only URLs.

Two consequences worth encoding:

- **stdio MCP runs locally** - the server process shares the filesystem and can
  read any local path you pass. A **remote** (streamable-http) deployment cannot
  read your local paths; in that topology only URLs work.
- **Flash-mode limits can read as upload failures.** A local file over 10 MB /
  20 pages in flash mode is rejected server-side, which surfaces like "the file
  didn't upload." Switch to Precision Extract (token) for larger files, or fall
  back to local `pdfplumber`.

### Selection rules

Encode these rules in every parse decision:

1. **Sensitive or large-but-private source → local pdfplumber, never upload.**
   MinerU is a cloud service; uploading leaks document content. Default to local
   parsing for anything the user marks private or that contains confidential
   material. This rule overrides all others — no MinerU call, regardless of layout
   complexity, when the document is sensitive.
2. **Default agent path → MCP server** (if available); fall back to CLI `extract`;
   fall back to SDK. Each is a thin wrapper over the same Open API, so the choice is
   about availability, not capability.
3. **Quick Parse** for small/quick previews (up to 10 MB / 20 pages, no token);
   **Precision Extract** with the `vlm` model for tables, formulas, dense layouts,
   and batches (token required, up to 200 MB / 200 pages, batch up to 200 files). Use
   Quick for a fast first look and Precision when structural fidelity matters.
4. **Always fall back to local pdfplumber** on MinerU failure, timeout, or quota
   exhaustion — never let a parsing outage block ingest. Note the fallback in
   provenance so the source can be re-parsed once MinerU is available again.
5. **Provenance records MinerU usage.** Captured markdown and extracted images are
   handed to `llm-wiki-ingest` exactly as a local parse would be, but the parsing
   metadata record notes that MinerU was used, naming the API mode, the model
   (`pipeline`/`vlm`/`MinerU-HTML`), and the integration path. This makes a re-parse
   triggerable after a model upgrade — the upgraded model can re-run over the same
   source because the prior parse is traceable.

### Fallback policy summary

When MinerU is attempted and anything goes wrong — network error, timeout, quota
exhausted, auth failure, unsupported file — do not surface the failure to the user as
a blocking error. Degrade silently to local `pdfplumber`, record the fallback in
provenance, and continue. The wiki must keep growing even when the cloud parser is
unreachable. The only case where no fallback exists is a format `pdfplumber` cannot
open at all, which is rare for valid PDFs.

### Sensitive-document rule (restated for emphasis)

MinerU is a cloud service. Uploading a document sends its content to a third party.
For sensitive, private, confidential, or regulated material, **never attempt
MinerU** — go straight to local `pdfplumber`, even if that means losing table and
formula fidelity. Fidelity is recoverable later; a leaked confidential document is
not. When sensitivity is uncertain, default to local and ask the user before any
upload.

## Ecosystem Reference

- MinerU Ecosystem: <https://github.com/opendatalab/MinerU-Ecosystem>
- API docs: <https://mineru.net/apiManage/docs>
