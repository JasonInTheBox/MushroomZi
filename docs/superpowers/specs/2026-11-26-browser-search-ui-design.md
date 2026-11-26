# Browser Search for the Analects — Design

**Status:** Approved and implemented 2026-11-26 (UTC).

## Intent

Add a bilingual search experience to the static Analects reader so readers can find passages by original Chinese, available text variants, English translations, and attributed Muller notes. Reuse the local TF-IDF baseline and keep queries in the browser; this is the next MVP milestone after the CLI evaluation.

## Current state

- The home page contains the UTC daily passage, lazy-loaded bilingual search, and a book-grouped catalog. Passage pages show the original and, where available, an English translation.
- `scripts/search_analects.py` indexes 1,072 source evidence records and ranks unique passage IDs. Its ten reviewed English and Traditional Chinese queries score Hit@5 0.90 and MRR 0.828.
- The app is a Next.js static export. Search runs in the browser using a generated static index; no runtime API exists. The source corpus is canonical JSON under `content/books/`.
- The production artifact contains 1,072 text records and measures 543,433 bytes raw and 105,554 bytes gzip on the Windows build (Python gzip level 9); raw totals vary across operating systems because generated JSON uses native line endings.

## Goals

- Search in English, Traditional Chinese, existing simplified variants, and pinyin where present.
- Show one result per passage, using its highest-scoring evidence record and preserving the evidence type, author, source title/URL when available, and citation.
- Keep source text, translations, scholarly interpretation, and generated project commentary distinct. Exclude generated commentary from search.
- Keep the site static, add no dependencies or hosted service, and send no query text to a server.
- Match the current Python baseline on the reviewed query fixture and measure the generated asset size.
- Preserve the existing book catalog, daily passage, and reader routes.

## Non-goals

- No search API, database, accounts, query analytics, embeddings, vector service, reranker, or LLM integration.
- No automatic Simplified/Traditional conversion, thematic filters, advanced search operators, or search UI on passage pages in the first version.
- No indexing of `project_explanation` or `modern_application` entries.
- No changes to canonical passage text or the source-import mapping.

## Constraints and trust rules

- Keep `content/books/` authoritative; the browser file is generated and disposable.
- Generate a compact text-only JSON artifact from the existing Python corpus loader and `TextRecord` shape. Do not store TF-IDF vectors in the artifact.
- Load the artifact only after the reader starts a non-empty search. Build the document vectors once in the browser, then reuse them for later queries.
- Use the same NFKC normalization, Latin word handling, Chinese character unigrams/bigrams, TF-IDF formula, cosine score, passage deduplication, and stable tie order as the Python CLI.
- Pinyin matching retains tone marks as stored; queries must include them. Do not strip diacritics in this milestone.
- The local development artifact may include locally visible draft text. The production artifact must include only rights-cleared translations and scholarly notes (`public_domain` or `licensed`), matching the static reader's publication gate. Originals and existing variants remain searchable. Always exclude generated commentary.
- Preserve citations and attribution in search output. A scholarly note must be labeled as a note, not as original text or translation.
- Follow the existing minimal reader style and keep the search input usable by keyboard and screen readers.

## Proposed experience

Place a bilingual search field on the home page above the book catalog. The field has a clear button, an accessible label, a loading/error state, and a no-results message. A non-empty query lazy-loads the static search data; clear or empty input returns to the ordinary catalog view.

Show up to five ranked results. Each result identifies the book and passage, labels the matching evidence type, displays an excerpt centered on matching text, shows its author and citation, links the source title when a URL is available, and links to the English and Chinese passage routes when available. Results show the matched source evidence without presenting it as generated explanation. Do not show a numeric relevance score to readers.

The interface remains on the home page. Search supports mixed English and Chinese queries using the existing lexical behavior; it does not promise semantic matches or automatic script conversion.

## Architecture

1. Extend the existing Python search command with an export mode that writes only text records and provenance to `web/public/search-index.json`.
2. Have `npm run dev` generate a local development artifact and `npm run build` validate the corpus, then generate a production-filtered artifact before Next.js static export.
3. Ignore the generated JSON file in Git. CI regenerates it as part of the existing build.
4. Add a small browser-side ranker and a client search component. Fetch once on first non-empty query, build the index once, and reuse it for subsequent queries.
5. Keep the Python CLI and its evaluation fixture as the reference. Add Node tests that compare browser results and aggregate metrics with the same reviewed English/Traditional Chinese cases.

```mermaid
flowchart LR
  C[Canonical book JSON] --> P[Python record exporter]
  P --> J[Generated static text index]
  J --> B[Browser ranker]
  U[Search query] --> B
  B --> R[Passage results with cited evidence]
```

## Approaches considered

1. **Text-only static records and a browser-built index — selected.** Estimated 100,527 bytes gzip for the current corpus. This minimizes download size and preserves static hosting; the browser computes the TF-IDF vectors once after search begins. It requires a tested TypeScript/JavaScript port of the tokenizer and ranker.
2. **Precomputed TF-IDF vectors.** Estimated 591,613 bytes gzip for a compact representation. It reduces browser index-building work but sends nearly six times more compressed data and still requires a browser tokenizer.
3. **A search API.** Avoids shipping a full corpus index to each browser, but adds a server, deployment and ongoing cost. It conflicts with the selected local-first approach and the MVP's no-service constraint.

## Verification

- Compare the browser ranker against the Python evaluation fixture: per-query first relevant ranks, Hit@5, and MRR must match.
- Test empty and non-matching queries, one-character Chinese queries, stable ties, evidence deduplication, rights filtering, and citation retention.
- Verify the production artifact excludes unpublishable text and generated commentary; verify development can still search local draft text.
- Measure the generated JSON's raw and compressed size and record actual numbers.
- Run corpus validation, Python tests, web tests, lint, and the static production build. Confirm the artifact is regenerated and is not tracked.
- Test keyboard operation, accessible result announcements, responsive behavior, and search-file failure handling.

## Risks and next milestone

Python and JavaScript Unicode normalization can differ on some characters; parity tests protect the reviewed language cases, while broader Unicode coverage remains a future evaluation task. The ten-query relevance set is small and diagnostic. The current English “study and practice” query still ranks passage 1.1 at 12 because the source translation record contains additional prose.

Builder check asked whether toneless pinyin should match tone-marked corpus text. The user chose to require tone marks, preserving the existing Python normalization and avoiding a separate diacritic-folding rule in the browser.

Implementation is complete on the `browser-search-ui` branch from local `main`, without creating another worktree. The next milestone is to expand the reviewed relevance set with simplified Chinese and pinyin queries, then improve ranking based on measured failures.
