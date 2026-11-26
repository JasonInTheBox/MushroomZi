# Browser Search for the Analects Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a bilingual, client-side lexical search to the static Analects home page with cited evidence and no search service.

**Architecture:** Export text-only search records from the canonical JSON using the existing Python search code. Load that generated JSON on a non-empty query, build the same TF-IDF index in a small browser module, and show up to five cited passage results. Development may include draft records; production export filters translations and scholarly notes through the existing rights gate.

**Tech Stack:** Existing Python standard library, Next.js/React/TypeScript, a pure JavaScript `.mjs` search module tested with Node's built-in `node:test`; no new dependencies.

**Spec:** `docs/superpowers/specs/2026-11-26-browser-search-ui-design.md`

## Global Constraints

- Keep `content/books/` authoritative; the browser file is generated and disposable.
- Keep the site static, add no dependencies or hosted service, and send no query text to a server.
- Exclude generated project commentary from search.
- Production search data includes only rights-cleared translations and scholarly notes (`public_domain` or `licensed`); development may include locally visible drafts.
- Pinyin matching retains tone marks as stored; queries must include them.
- Show the highest-scoring evidence once per passage, preserving its type, author, and citation.
- Load the text artifact only after the reader starts a non-empty search; show at most five ranked results.
- Activate the existing root `.venv` for Python commands; run web commands from `web/`.

## Review Focus

- A production export cannot expose an `unverified` translation or scholarly note; test `test_export_publishable_only_filters_rights`.
- Generated explanations and applications never appear in exported records; test `test_export_excludes_generated_commentary`.
- A one-character Han query remains searchable and toneless pinyin does not match tone-marked text; test `test_chinese_unigrams_and_pinyin_tones`.
- Empty, whitespace, and non-matching queries return no results without crashing; test `test_empty_and_nonmatching_queries_return_no_results`.
- A rejected or non-success search-index fetch produces a recoverable error state; test `test_load_search_records_rejects_failed_response` and verify the UI retry state.

---

### Task 1: Export rights-aware text records

**Files:**
- Modify: `scripts/search_analects.py`
- Modify: `scripts/test_search_analects.py`

**Interfaces:**
- `build_records(books_dir: Path, publishable_only: bool = False) -> tuple[TextRecord, ...]` returns deterministic source records and applies the publication rights filter when requested.
- `export_records(books_dir: Path, output_path: Path, publishable_only: bool = False) -> int` writes UTF-8 JSON shaped as `{"version": 1, "records": [...]}` and returns the record count. Each record has `passage_id`, `field`, `text`, `author`, and `citation`; no vectors or generated commentary are serialized.
- CLI mode `--export-records PATH [--publishable-only]` is mutually exclusive with `--query` and `--evaluate`.

- [x] **Step 1: Add exporter tests first**

Test deterministic record output and provenance; generated commentary exclusion; default development export including draft text; and production filtering that retains originals but removes unpublishable translations and scholarly notes.

- [x] **Step 2: Run the focused tests and confirm they fail**

Run: `python -m unittest discover -s scripts -p test_search_analects.py -v`
Expected: FAIL because record export and its CLI mode are not implemented.

- [x] **Step 3: Implement shared record extraction and export**

Make `build_index` consume the same record extraction helper so the CLI and browser artifact cannot diverge on searchable fields. Apply rights filtering only for `publishable_only=True`; preserve the current local CLI behavior by default.

- [x] **Step 4: Run the focused Python tests**

Run: `python -m unittest discover -s scripts -p test_search_analects.py -v`
Expected: exporter tests and all existing search tests pass.

- [x] **Step 5: Commit the exporter**

```bash
git add scripts/search_analects.py scripts/test_search_analects.py
git commit -m "feat: export browser search records"
```

### Task 2: Port the ranker to the browser

**Files:**
- Create: `web/src/lib/search.mjs`
- Create: `web/src/lib/search.test.mjs`

**Interfaces:**
- `TextRecord = { passage_id: string; field: string; text: string; author: string; citation: string }` is the shared Python-export/browser input shape.
- `tokenize(text: string) -> string[]`
- `buildSearchIndex(records: TextRecord[]) -> SearchIndex`
- `search(index: SearchIndex, query: string, limit = 5) -> SearchResult[]`; each result carries `passage_id`, `score`, `evidence`, and `has_english_translation`.
- `evaluateSearch(index: SearchIndex, cases: EvaluationCase[]) -> EvaluationSummary`, where each case has `query`, `language`, and `relevant_passage_ids` and the summary reports query count, Hit@5, MRR, and first relevant ranks.
- `loadSearchRecords() -> Promise<TextRecord[]>` fetches `/search-index.json` and rejects non-success responses.
- `SearchIndex` stores records, IDF values, normalized document vectors, and the set of passages with an English translation.

- [x] **Step 1: Add focused Node tests first**

Test English words, NFKC normalization, Han unigrams/bigrams, a one-character query, required pinyin tone marks, empty/no-match behavior, stable ties, per-passage deduplication with best evidence, and the failed-fetch path. Load `scripts/fixtures/search-evaluation.json` and assert first relevant ranks `[12, 1, 5, 1, 1, 1, 1, 1, 1, 1]`, Hit@5 `0.9`, and MRR `0.8283333333333334`.

- [x] **Step 2: Run the focused Node tests and confirm they fail**

Run from `web/`: `npm test -- src/lib/search.test.mjs`
Expected: FAIL because `search.mjs` is not implemented.

- [x] **Step 3: Implement the pure browser ranker**

Use the Python baseline's NFKC/case-fold behavior, token categories, TF-IDF weights, cosine score, stable passage-ID tie break, and highest-evidence aggregation. Keep the module dependency-free and add JSDoc types for the TypeScript caller.

- [x] **Step 4: Run the focused and complete Node tests**

Run from `web/`: `npm test`
Expected: the search tests and existing daily-passage tests pass.

- [x] **Step 5: Commit the ranker**

```bash
git add web/src/lib/search.mjs web/src/lib/search.test.mjs
git commit -m "feat: add browser Analects ranker"
```

### Task 3: Generate the static search asset

**Files:**
- Modify: `web/package.json`
- Modify: `.gitignore`

**Interfaces:**
- `npm run dev` runs a `predev` export to `web/public/search-index.json`, including locally visible draft records.
- `npm run build` runs corpus validation, then exports the same path with `--publishable-only` before static export.
- `.gitignore` excludes only `web/public/search-index.json`; no other public assets are ignored.

- [x] **Step 1: Configure dev/build generation and ignore the output**

Use the existing Python virtual environment and existing script. The exporter creates `web/public/` if needed. Keep production rights filtering explicit in `prebuild`.

- [x] **Step 2: Verify both generation modes**

Run from `web/`: `npm run predev` and `npm run prebuild`; then from the repository root run `git status --short --ignored -- web/public/search-index.json`.
Expected: each command writes valid JSON; production output omits unpublishable records; Git reports the generated artifact as ignored.

- [x] **Step 3: Commit the build integration**

```bash
git add web/package.json .gitignore
git commit -m "build: generate static search data"
```

### Task 4: Add the bilingual home-page search

**Files:**
- Create: `web/src/components/passage-search.tsx`
- Modify: `web/src/app/(home)/page.tsx`
- Modify: `web/src/lib/search.test.mjs` (only if additional pure behavior tests are needed)

**Interfaces:**
- `PassageSearch` is a client component rendered above the book catalog.
- It fetches and builds the index once on the first non-empty query, reuses it, and shows at most five results.
- Each result identifies the passage, evidence type, short excerpt, author/citation, and available English/Chinese links. No numeric score is shown.

- [x] **Step 1: Implement loading, query, clear, error, and result states**

Use a labeled search input, bilingual instructions/status text, an accessible clear button, and a polite live region. Results render between the search field and the existing catalog; empty input removes the results. A failed index load shows a retry path; no query is sent to a service.

- [x] **Step 2: Add the component to the home page**

Place search before the catalog without changing daily-passage selection or passage routes. Preserve both language links when available and never link an English route for a passage with no published English translation.

- [x] **Step 3: Run checks and manually verify the user flow**

Run from `web/`: `npm test`, `npm run lint`, and `npm run build`.
Expected: all commands pass; the static export includes `/search-index.json`; initial page load does not fetch the index; search loads it once; results, no-results, clear, keyboard use, and retry state work.

- [x] **Step 4: Commit the UI**

```bash
git add "web/src/app/(home)/page.tsx" web/src/components/passage-search.tsx web/src/lib/search.test.mjs
git commit -m "feat: add bilingual browser search"
```

### Task 5: Update documentation and verify the release candidate

**Files:**
- Modify: `README.md`
- Modify: `docs/architecture-decisions.md`
- Modify: `docs/product-specification.md`
- Modify: `docs/superpowers/specs/2026-11-26-browser-search-ui-design.md`
- Modify: `docs/superpowers/plans/2026-11-26-browser-search-ui.md` (progress)
- Modify: `web/src/lib/search.test.mjs` (Python interpreter discovery for clean CI)

- [x] **Step 1: Record the implemented search experience**

Document the search behavior, local/static architecture, generation commands, measured artifact size, rights behavior, and the next quality/relevance milestone. Do not describe the CLI evaluation scores as general search-quality guarantees.

- [x] **Step 2: Run final project verification**

From the repository root, activate `.venv` and run `python scripts/validate_corpus.py`, `python -m unittest discover -s scripts -v`, `git diff --check`; from `web/`, run `npm test`, `npm run lint`, and `npm run build`.
Expected: all checks pass, production output contains the rights-filtered search artifact, no generated artifact is tracked, and corpus JSON is unchanged.

- [x] **Step 3: Commit documentation and final status**

```bash
git add README.md docs/architecture-decisions.md
git commit -m "docs: record browser search MVP"
```

## Final review follow-up

- Added source title and URL to exported records; search results now retain linked source attribution and place truncated excerpts around matching query text.
- Clear and Retry now return keyboard focus to the search field. Browser verification confirmed source links, matching excerpts, and Clear focus. The final Retry-focus recheck could not reach the error state because the local dev server continued serving its cached index after the file was temporarily moved; the failed-fetch ranker test passed.
- Final release gate passed: corpus validation, all 58 Python tests, all 16 web tests, lint, static build, and generated production index (1,072 records; Windows build 543,433 raw / 105,554 gzip bytes).
- Deferred minor: a very long pasted Han query can exceed JavaScript's spread-argument limit during tokenization. The recorded artifact size is labeled as a Windows measurement because generated JSON line endings vary by build OS.
- The reviewer did not assess semantic relevance beyond the ten-query fixture or complete Unicode case-fold equivalence; both remain future evaluation areas.
