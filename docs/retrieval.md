# Retrieval and evaluation

**Current:** CPU/browser TF-IDF with passage-level best evidence. **Target:** versioned passage-evidence retrieval, measured additions and a preserved local fallback.

## Historical baseline

At Git revision `758cc67` the ten English and Traditional Chinese queries scored Hit@5 **0.90** and MRR **0.8283**. “Study and practice” ranked 1.1 twelfth. Extra prose in its earlier English record may contribute. The Windows export contained 1,072 search records at 543,433 raw bytes and 977 passage pages. Build byte counts can vary by line endings.

The same revision passed 58 Python and 16 Node tests, lint and the production build. The [migration inspection](corpus-source-migration.md#existing-corpus-and-setup) records the subsequent path repair.

## Active Legge fixture

The ten-query fixture uses five English phrases from Legge and keeps the five Traditional Chinese anchors. Python and browser TF-IDF agree on rank 1 for every case, with Hit@5 **1.0** and MRR **1.0**. These are smoke-test results on revised queries. A broader comparison of relevance across editions needs a shared evaluation set. The local export has 1,073 search records, including Legge's English for 14.28 and Muller's retained record for 14.37.

## Phase 3 bilingual benchmark

Run `python scripts/benchmark_search.py --rounds 100` from the repository root. Both rankers use the same 1,073 publishable evidence records across 489 passages, with the same tokenizer, best evidence per passage, and passage-ID tie break. The runner fingerprints the evidence and emits every ranked target and top-five result set. The [benchmark fixture](../scripts/fixtures/bilingual-search-benchmark.json) has 10 tuning queries, 24 held-out queries with disjoint target passages, and six separate coverage diagnostics. The labels were assembled for this benchmark and measure whether each query retrieves its intended passage.

The tuning grid evaluated 12 BM25 settings. It selected `k1 = 1.2`, `b = 0.25` by mean reciprocal rank (MRR), breaking ties with Hit@5 and then grid order. BM25 reached 1.000 MRR on tuning queries and TF-IDF reached 0.950. The held-out comparison favored TF-IDF on both Hit@5 and MRR.

| Held-out metric | TF-IDF | BM25 |
| --- | ---: | ---: |
| Target ranked first | 17/24 | 17/24 |
| Target in top five | 23/24 | 20/24 |
| MRR | 0.806 | 0.784 |
| English top five | 11/12 | 9/12 |
| Traditional Chinese top five | 9/9 | 8/9 |
| Simplified Chinese top five | 3/3 | 3/3 |
| Warm Python top-five latency, p50 / p95 | 1.29 / 2.32 ms | 1.27 / 2.29 ms |
| Python index build, p50 | 81.4 ms | 76.6 ms |

Timing used 2,400 warm query runs per ranker on the local Windows machine. Index timing used seven builds per ranker and excludes corpus loading. The browser TF-IDF module matched Python on the top five and first relevant rank for all 30 held-out and coverage queries.

For “learn from the past and discover the new” (2.11), the target fell from rank 3 with TF-IDF to 18 with BM25. For “upright sincere and observant friends” (16.4), BM25 improved the target from 4 to 2. “Study and practice” (1.1) missed the top five with both. The two tone-marked queries for 1.1 ranked first with both, while the two queries for passages without pinyin records missed. The tone-free query for 1.1 also missed.

Keep TF-IDF in the reader on this evidence. The small fixture supports a local comparison. A broader independently reviewed set and expanded pinyin coverage are still open. [BM25 reference](https://www.emerald.com/ftinr/article-abstract/4/1-2/1/1326508/The-Probabilistic-Relevance-Framework-BM25-and?redirectedFrom=fulltext)

## Phase 4 local semantic benchmark

Use a separate Python 3.12 environment for the CPU benchmark. Download the dense model files once into the ignored local directory. The runner loads the snapshot from disk and checks the official weights digest before inference. [Pinned BGE-M3 snapshot](https://huggingface.co/BAAI/bge-m3/tree/5617a9f61b028005a4858fdac845db406aefb181)

```powershell
uv venv --python 3.12 .venv/semantic
uv pip install --python .venv/semantic/Scripts/python.exe --index-url https://download.pytorch.org/whl/cpu "torch==2.9.1"
uv pip install --python .venv/semantic/Scripts/python.exe -r requirements.txt "sentence-transformers==5.1.2" "transformers==4.57.3"
.venv/semantic/Scripts/hf.exe download BAAI/bge-m3 --revision 5617a9f61b028005a4858fdac845db406aefb181 --local-dir .venv/semantic-assets/model config.json config_sentence_transformers.json modules.json sentence_bert_config.json 1_Pooling/config.json tokenizer.json tokenizer_config.json special_tokens_map.json sentencepiece.bpe.model pytorch_model.bin
.venv/semantic/Scripts/python.exe scripts/benchmark_semantic_search.py --model-dir .venv/semantic-assets/model --threads 8 --batch-size 8 --rounds 3
```

To check exact cosine in PostgreSQL as well, set `MUSHROOM_ZI_SEMANTIC_DATABASE_URL` to the local Supabase database URL before running the script. This check builds a temporary table and rolls back the transaction. The runner emits the first relevant rank and top five for each query with separate timing for query encoding and vector ranking.

Both rankers use the same 1,073 publishable evidence records and the same passage deduplication rule. The evaluation keeps the 24 held-out Phase 3 queries and reports 12 new paraphrases on disjoint target passages separately. The new targets were checked against the corpus and have yet to receive independent relevance review. Pinyin and Simplified Chinese coverage diagnostics form a separate slice. [Paraphrase fixture](../scripts/fixtures/semantic-search-challenge.json)

| Query set | TF-IDF Hit@5 | BGE-M3 Hit@5 | TF-IDF MRR | BGE-M3 MRR |
| --- | ---: | ---: | ---: | ---: |
| Phase 3 held-out | 23/24 | 20/24 | 0.806 | 0.734 |
| Paraphrase challenge | 3/12 | 7/12 | 0.170 | 0.555 |
| Coverage diagnostics | 3/6 | 4/6 | 0.500 | 0.670 |

The curated paraphrases favored BGE-M3 in English (3/6 top-five hits versus 1/6) and Traditional Chinese (3/3 versus 0/3). TF-IDF led on Simplified Chinese paraphrases (2/3 versus 1/3). BGE-M3 raised the “one load of soil” paraphrase for 9.19 from rank 27 to 1. “Study and practice” for 1.1 improved from rank 262 to 15 and remained below the top five. For the exact classical phrase “己欲立而立人” (6.30), TF-IDF ranked the target first and BGE-M3 ranked it 24th.

On the local Intel i5-13600K with eight PyTorch CPU threads, the 1,024-dimensional float32 document vectors took 137.5 seconds to encode and occupied 4.19 MiB as a raw matrix. Across 108 single-query runs per ranker, warm TF-IDF took 1.81 ms median and 3.27 ms p95. BGE-M3 took 79.62 ms median and 134.08 ms p95 end to end. Median query encoding was 78.03 ms and median in-memory cosine plus passage grouping was 1.37 ms.

pgvector 0.8.2 matched the in-memory top five on all 42 queries. Its median 48.54 ms includes the local round trip, fetching scores for all 1,073 evidence rows, and grouping passages in Python. The benchmark uses exact cosine and a temporary table. The next retrieval experiment is hybrid fusion with TF-IDF retained as the reader's lexical ranker.

```mermaid
flowchart LR
  Q[Query] --> N[Normalize and apply eligibility/metadata filters]
  N --> T[TF-IDF]
  N --> B[BM25]
  N --> E[BGE-M3 tokenizer and encoder]
  E --> P[1024 floats and pgvector cosine]
  T --> F[Reciprocal Rank Fusion by evidence ID]
  B --> F
  P --> F
  F --> R[Cross-encoder over top candidate pairs]
  R --> O[Group passages with multiple evidence records or supply RAG]
```

## Ranking

- **Index time:** Derive one document per short content item, treating original, variants, each translation and each note as independent identities. Start with `<content_id>#whole`. For long content use source-reviewed anchors or versioned derived chunks with text spans. Identity for comparisons is `(corpus release, document ID)`, with identical document IDs shared by all rankers in one release. Hash content and preprocessing separately. Keep writing system, language and content type as metadata. Exclude generated commentary and unapproved sources from retrieval.
- **Lexical query time:** Apply NFKC and case normalization to search copies, with English word tokens and Han character unigrams/bigrams. Test Simplified/Traditional equivalence and tone-free pinyin as explicit experiments. Filters restrict candidates consistently, including before top-k and reranking. TF-IDF assigns each term a weight using its within-document frequency and inverse document frequency. Existing `idf(t)=1+ln((N+1)/(df(t)+1))` helps distinctive tokens; unit normalization makes similarity a dot product. BM25 saturates repeated-term gains and adjusts for document length. Tune `k1` and `b` on dev examples. Keep existing sentence/passage behavior stable in the browser until improved coverage warrants a change.
- **Dense query time:** The BGE-M3 tokenizer maps text into model input token IDs. Its encoder maps those to a fixed 1,024-dimensional vector representing learned text features. Sentence Transformers handles batching/inference with PyTorch. Compute cosine similarity `q·d/(||q|| ||d||)`, with pgvector cosine distance `1 - similarity`. A zero vector is invalid for cosine. Exact filtered search is enough to start. Compare filtered HNSW with exact before enabling it. Pin model digest, precision, preprocessing and configuration. [BGE-M3 model card](https://huggingface.co/BAAI/bge-m3) · [pgvector operator and index reference](https://github.com/pgvector/pgvector)
- **Hybrid:** Retrieve lists concurrently under a shared deadline. Use weighted RRF `sum(w_i/(k+rank_i))`, ranks start at 1 and missing lists contribute zero. Example with k=60 and weights 1: ranks 1 and 3 yield 0.0323, while rank 1 alone yields 0.0164. Start experiments with k=60, equal weights, 30 candidates per retriever and a 20-pair reranking budget. Tune against dev data. Tie-break with stable document ID. Rights and locale filters apply before candidate selection. Collapse exact same evidence IDs across rankers, then group by passage after reranking and retain several perspectives per passage. RAG context is selected by evidence ID under a separate token budget.
- **Rerank:** The cross-encoder reads the query and evidence together and scores their relationship, so limit this slower stage to shortlisted candidates. Evaluate BGE reranker against fused scores and query groups; use fusion order when the optional reranker times out. An allowed lexical-only fallback must report actual mode. An empty rights-filtered result is distinct from a provider outage. [BAAI reranker model card](https://huggingface.co/BAAI/bge-reranker-v2-m3)

## Reproducible retrieval experiments

Keep the ten-case fixture as a smoke baseline. Build human-reviewed dev and held-out splits by query family and relevant passage to reduce leakage. Cover exact/classical text, Simplified and Traditional Chinese, modern Chinese, pinyin, English, cross-language, conceptual, ambiguous, spelling variants and no relevant result. Annotate relevance separately for passage and evidence IDs, with graded qrels for nDCG. Label no-result cases and measure abstention separately. Use fixed tie rules and a pinned corpus and model manifest.

For later evaluation, add cross-edition conceptual queries and expand Unicode and bilingual coverage. The [Legge migration](corpus-source-migration.md) preserves printed locators in the search citations. The current Python and browser parity test compares the same corpus projection.

Compare TF-IDF, BM25 and semantic alone, all three pairs, all-three fusion, reranking on/off, different filter policies, and exact versus HNSW. Report Precision@K (fraction of top K that are relevant), Recall@K (fraction of relevant items retrieved), Hit@K (any relevant item), MRR (mean inverse rank of first relevant), and nDCG (graded relevance discounted by rank and normalized to ideal order). Report per-language/cross-language slices, coverage, p50/p95, build time, bytes, embedding and reranking time. Keep baseline ranks visible. Advance when improvements and latency trade-offs are supported by held-out data and the user-reviewed release targets.
