# Local Analects Search Baseline Design

**Status:** Implemented 2026-11-25 (UTC).

## Intent

Build a small offline retrieval prototype so we can measure how well simple lexical search finds relevant Analects passages before adding search to the website. This advances the selected local-first stack and keeps the canonical corpus as the source of truth.

## Goals

- Search all corpus passages with a local Python command.
- Rank unique passage IDs using TF-IDF and cosine similarity.
- Preserve the matched text type, author, and source citation in each result.
- Evaluate English and Traditional Chinese queries against a small hand-reviewed relevance set.
- Keep source strings unchanged; normalization and tokens exist only during retrieval.

## Non-goals

- No website search UI, API, database, model provider, embedding model, or new dependency.
- No indexing of AI-generated project explanation or modern application in the first baseline; keep generated material distinct from source-grounded retrieval.
- No simplified-Chinese conversion. Only corpus text and variants already present are searchable; simplified-query coverage will remain limited until the corpus has more simplified variants or a reviewed conversion method.

## Corpus and provenance

Create separate searchable text records for each passage's classical Chinese original, any existing original-text variants, attributed English translations, and A. Charles Muller's scholarly interpretations and footnotes. Keep each record tied to its passage and source citation. A result may expose a translation or scholarly note as the matching evidence, with its author and citation visible; it must not present a scholarly note as the original text.

The current corpus has 489 passages, 488 English translations, 93 Muller scholarly entries, and 8 generated commentary entries. Generated entries remain outside this source-retrieval baseline. The corpus JSON is read-only input to the search command.

## Approaches considered

1. **Local Python retrieval and evaluation (selected):** build an offline tokenizer, TF-IDF/cosine ranker, and hand-reviewed bilingual evaluation set. It gives us a repeatable quality baseline with no service or package cost.
2. **Browser keyword search first:** delivers a visible feature sooner, but leaves ranking quality and Chinese tokenization unmeasured.
3. **Preprocessing only:** creates normalization and tokenization groundwork, while deferring ranked results and relevance measurement.

## Proposed implementation

- Add one CLI under `scripts/` that reads the existing JSON files and accepts a query plus a result limit.
- Reuse the corpus JSON loader from `scripts/validate_corpus.py`.
- Normalize compatibility forms with Python's Unicode standard library, lowercase Latin text, tokenize English words, and use Chinese character unigrams and adjacent bigrams. This avoids assuming whitespace word boundaries in classical Chinese.
- Build a small in-memory TF-IDF index and rank by cosine similarity. Aggregate matches by passage so each passage appears at most once; show the highest-scoring evidence record and its provenance.
- Add a compact evaluation fixture with English and Traditional Chinese queries, reviewed relevant passage IDs, and Hit@5 plus mean reciprocal rank. These scores are diagnostics for this query set, not claims about general search quality.
- Keep implementation and evaluation in the existing Python scripts layout. Do not add dependencies or alter source records.

## Verification

- Run the CLI against known English and Traditional Chinese queries and confirm result IDs, match fields, and citations.
- Run the evaluation command and inspect Hit@5 and mean reciprocal rank for the hand-reviewed query set.
- Confirm source corpus files remain unchanged and existing corpus validation still works.

## Risks and next milestone

Character n-grams provide lexical matches rather than semantic understanding. Simplified Chinese queries may miss Traditional-only text. The hand-reviewed ten-query set scored Hit@5 0.90 and MRR 0.828; “study and practice” reached passage 1.1 at rank 12 because its 874-character English record includes additional prose. Keep this miss visible as a baseline finding. The next milestone can evaluate a browser search interface that reuses the measured retrieval behavior.
