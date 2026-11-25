# Local Analects Search Baseline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an offline Python CLI that ranks Analects passages and measures lexical retrieval against reviewed English and Traditional Chinese queries.

**Architecture:** Read the versioned book JSON as immutable input. Create separate evidence records for original text, existing variants, English translations, and Muller scholarly notes; rank them with a small in-memory TF-IDF/cosine index and return each passage once with its best evidence and citation. Generated project commentary stays outside this source retrieval baseline.

**Tech Stack:** Existing Python environment, standard library, current corpus JSON and `scripts/validate_corpus.py` loader; no new package.

**Spec:** `docs/superpowers/specs/2026-11-25-local-search-baseline-design.md`

## Global Constraints

- Keep the corpus JSON read-only and authoritative.
- Keep source text, translations, scholarly notes, and generated commentary clearly distinguished.
- Use only standard-library preprocessing and ranking; add no dependency, UI, API, database, or model provider.
- Evaluate English and Traditional Chinese queries; simplified-query coverage is limited to variants already in the corpus.
- Preserve source author and citation in search output.
- Use the existing project-root virtual environment for Python commands; this worktree has no local `.venv`.

## Review Focus

- Empty or whitespace queries return no results; test `test_empty_query_returns_no_results`.
- A one-character Chinese query remains searchable; test `test_chinese_unigrams_and_bigrams`.
- A passage matching through multiple text fields appears once with its highest-scoring evidence; test `test_results_deduplicate_by_passage_and_keep_best_evidence`.
- A source-only passage remains searchable without a translation; test `test_source_only_passage_is_searchable`.
- Equal scores have stable ordering; test `test_ties_are_stable`.
- A non-positive result limit is rejected; test `test_limit_must_be_positive`.
- The query CLI prints ranked passage evidence and citation; test `test_query_cli_prints_cited_result`.

---

### Task 1: Build the local lexical ranker

**Files:**
- Create: `scripts/search_analects.py`
- Create: `scripts/test_search_analects.py`

**Interfaces:**
- `TextRecord(passage_id, field, text, author, citation)` keeps each searchable field and its provenance together.
- `SearchIndex(records, idf, vectors)` stores the records and normalized document vectors.
- `SearchResult(passage_id, score, evidence)` returns one best-scoring evidence record per passage.
- `tokenize(text: str) -> list[str]`
- `build_index(books_dir: Path) -> SearchIndex`
- `search(index: SearchIndex, query: str, limit: int = 5) -> list[SearchResult]`

- [x] **Step 1: Add focused tests for tokenization and ranking**

Test English word tokens, Chinese unigrams and adjacent bigrams, exact-match ranking, evidence citation retention, duplicate passage aggregation, source-only passages, empty queries, stable ties, invalid limits, and query CLI output using a temporary two-passage corpus fixture. Keep each failure behavior in a separate test.

- [x] **Step 2: Run the focused tests and confirm they fail**

Run: `python -m unittest discover -s scripts -p test_search_analects.py -v`
Expected: FAIL while importing the not-yet-implemented `search_analects` module.

- [x] **Step 3: Implement corpus records and the in-memory index**

Use Unicode NFKC normalization and case folding; tokenize Latin words and emit Chinese character unigrams and adjacent bigrams. For each non-empty evidence record, calculate `tf = 1 + ln(count)` and smoothed `idf = ln((1 + N) / (1 + df)) + 1`, then L2-normalize vectors. Score a query by cosine similarity, aggregate by passage using its highest evidence score, and sort ties by passage ID. Reject `limit < 1`; return an empty list when the query has no tokens or no overlap. Add the `--query` and `--limit` CLI mode, printing the evidence field, author, citation, and score.

- [x] **Step 4: Run the focused tests and confirm they pass**

Run: `python -m unittest discover -s scripts -p test_search_analects.py -v`
Expected: all ranker tests pass.

### Task 2: Add the bilingual retrieval evaluation

**Files:**
- Modify: `scripts/search_analects.py`
- Create: `scripts/fixtures/search-evaluation.json`
- Modify: `scripts/test_search_analects.py`

**Interfaces:**
- `evaluate(index: SearchIndex, cases: list[dict]) -> dict` reports query count, Hit@5, mean reciprocal rank over the full ranking, and per-query first relevant rank.
- CLI mode `--query TEXT [--limit N]` prints ranked passage evidence; `--evaluate` prints the evaluation summary. The modes are mutually exclusive.
- Each fixture case has `query`, `language`, and `relevant_passage_ids` fields.

- [x] **Step 1: Add `test_evaluate_reports_hit_at_5_and_mrr` with known rankings**

Use two synthetic queries: one has a relevant result at rank 1, and one has no relevant result. Assert `hit_at_5 == 0.5` and `mrr == 0.5`. Also add `test_mrr_includes_relevant_passages_beyond_top_5`; a relevant result at rank 6 must give `hit_at_5 == 0.0`, `mrr == 1 / 6`, and `first_relevant_rank == 6`.

- [x] **Step 2: Run the evaluator test and confirm it fails**

Run: `python -m unittest discover -s scripts -p test_search_analects.py -v`
Expected: FAIL because `evaluate` is not implemented.

- [x] **Step 3: Implement evaluation and CLI argument handling**

Add a hand-reviewed fixture with at least five English and five Traditional Chinese queries. Include original-text, translation, and Muller-note queries, with relevant passage IDs verified against the corpus. Add `--evaluate` and require exactly one of `--query` or `--evaluate`.

- [x] **Step 4: Run the evaluator test and confirm it passes**

Run: `python -m unittest discover -s scripts -p test_search_analects.py -v`
Expected: the synthetic metric assertions pass.

- [x] **Step 5: Run both CLI modes against the real corpus**

Run: `python scripts/search_analects.py --query "學而時習" --limit 5` and `python scripts/search_analects.py --evaluate`.
Expected: the first ranks `analects.01.01` with its original-text citation; evaluation prints metrics and per-query results without changing corpus files.

### Task 3: Document the tool and update the roadmap

**Files:**
- Modify: `README.md`
- Modify: `docs/architecture-decisions.md`
- Modify: `docs/superpowers/specs/2026-11-25-local-search-baseline-design.md`
- Modify: `docs/superpowers/plans/2026-11-25-local-search-baseline.md`

- [x] **Step 1: Document setup and CLI use**

Add the local search and evaluation commands to README. Mark the design implemented and the plan steps complete. Update the learning sequence to record preprocessing/search baseline as complete and browser integration as the next milestone.

- [x] **Step 2: Run the project checks and review the final diff**

Activate the existing project environment with `& '..\..\.venv\Scripts\Activate.ps1'` from this worktree, then run corpus validation, `python -m unittest discover -s scripts -v`, the CLI evaluation, and `git diff --check`.
Expected: corpus validation and all script tests pass; the evaluation prints results; the diff check reports no whitespace errors; no corpus JSON is modified.

- [x] **Step 3: Commit the reviewed milestone on `search-baseline`**

```bash
git add README.md docs scripts
git commit -m "feat: add local Analects search baseline"
```

### Task 4: Put the reviewed change on `main`

**Files:**
- No source files; update Git branch state only.

- [ ] **Step 1: Fast-forward the primary checkout to the completed feature commit**

After the feature branch commit is complete, use the primary checkout at `C:\Users\Junjie Liu\Desktop\MushroomZi` and run `git merge --ff-only search-baseline` while on `main`.
Expected: `main` contains the search baseline commit and the primary checkout is clean. If the branch has first been merged on GitHub, fetch `origin` and fast-forward local `main` to `origin/main` instead.

- [ ] **Step 2: Leave future work on direct feature branches**

Confirm the primary checkout is on clean `main`. For the next task, create a normal branch from this checkout; do not create another worktree unless requested.
