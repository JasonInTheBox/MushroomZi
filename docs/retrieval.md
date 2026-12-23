# Retrieval and evaluation

**Current:** CPU/browser TF-IDF with passage-level best evidence. **Target:** versioned passage-evidence retrieval, measured additions and a preserved local fallback.

## Phase 9A structured passage pilot

The [draft dataset](../content/annotations/analects-pilot.json) contains 20 passages, 38 explicitly marked turns and three contextual attributions. The [validator](../scripts/passage_annotations.py) checks IDs, participants, markers, original text digests and exact ordered spans. Run from the repository root in the semantic environment.

```powershell
.venv/semantic/Scripts/python.exe -X utf8 scripts/passage_annotations.py
.venv/semantic/Scripts/python.exe -X utf8 scripts/benchmark_annotations.py
```

### Editorial contract

- Look up the original edition and citation through the passage ID in `content/books/analects`. The digest covers the exact original text. Offsets are zero-based Unicode code points with an exclusive end, including punctuation and spaces. Narration between turns may be omitted. Turn text can include the introducing words and reported speech.
- A speaker ID names the outer speaker, while the addressee is a proposed audience and may be null. Check the longest matching alias first. In 12.07, the last two replies begin with bare 曰. Their attribution to Confucius depends on context. In 12.22, Fan Chi reports an earlier reply to Zixia. The nested words require separate review before automated attribution.
- The first theme is primary. Other themes, teaching summaries, applications, possible questions and links are editorial suggestions. A relationship expresses topical proximity without claiming agreement. No outside scholarship has been imported. All entries are AI drafts, including those with explicit markers. A valid span proves textual alignment only.
- Before promotion, compare each turn with the original and aligned Legge translation using [`scripts/review_annotations.py`](../scripts/review_annotations.py) (`--status`, `--show`, `--decide`, or `--serve`). The `--serve` page accepts requests only from itself, so another open website cannot record a decision. Record `reviewedBy`, `reviewedAt`, and any `reviewNote`; the validator rejects `approved` entries without attribution and rejects stale approval metadata on `draft` entries. Preserve unresolved cases. Keep evaluation questions and their relevance judgments outside the index.

### Retrieval results

The [benchmark](../scripts/benchmark_annotations.py) compares all 502 passages using the existing BM25 and BGE-M3 fusion. Each step appends one search record per annotated passage. The last step adds participant aliases and primary themes of linked passages. Each row includes all previous fields.

| Index | Open Hit@1 | Open Hit@3 | Open MRR | Matched Hit@3 | Search Hit@3 | Search Hit@5 |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 3/8 | 6/8 | 0.577 | 11/12 | 21/24 | 23/24 |
| Add themes | 3/8 | 6/8 | 0.594 | 11/12 | 22/24 | 24/24 |
| Add bilingual teaching summaries | 6/8 | 7/8 | 0.813 | 12/12 | 23/24 | 24/24 |
| Add questions and applications | 7/8 | 8/8 | 0.917 | 12/12 | 23/24 | 24/24 |
| Add aliases and relationships | 7/8 | 8/8 | 0.917 | 12/12 | 23/24 | 24/24 |

The 1.16 target moved from rank 34 to 6 with themes and then to 1 with questions and applications. The 19.21 target moved from 4 to 1 with the teaching summary. No target rank changed for the 16 search questions whose accepted passages were all outside the pilot. The matched fixture gives direct support grade 2 and related material grade 1. Other passages are unjudged. Direct evidence outranked the paired distractor on all 12 questions even at baseline. Missing targets contribute zero reciprocal rank. The benchmark shares one dense scoring pass across variants and reports estimated warm retrieval time, excluding index creation and generation.

The annotations were written with knowledge of the existing examples. All eight open targets and all six matched topics have draft annotations. These are development results with unequal coverage. They cannot establish the effect of annotating the whole corpus. Compare with a separate, independently labeled set after freezing the annotations.

### Phase 9A.3 independent bilingual ablation

Run `.venv/semantic/Scripts/python.exe -X utf8 scripts/benchmark_annotations.py --independent` against the frozen 16-query fixture [`evaluations/retrieval-independent.json`](../evaluations/retrieval-independent.json) (8 unseen bilingual queries targeting pilot passages and 8 unannotated control passages outside the pilot). Each single field is tested in isolation on top of the 502-passage baseline to measure both lift and partial-coverage crowding regressions:

| Variant | Annotated Hit@1 | Annotated Hit@3 | Annotated MRR | Unannotated Hit@1 | Unannotated MRR | Unannotated regressions |
|---|---:|---:|---:|---:|---:|---:|
| `baseline` | 6/8 | 7/8 | 0.8125 | 6/8 | 0.7917 | 0 |
| `only.themes` | 6/8 | 7/8 | 0.8125 | 6/8 | 0.7917 | 0 |
| `only.teaching` | 7/8 | 8/8 | 0.9375 | 6/8 | 0.7865 | 1 (rank 6→8) |
| `only.application` | 6/8 | 7/8 | 0.8173 | 6/8 | 0.7917 | 0 |
| `only.question` | 7/8 | 8/8 | 0.9375 | 5/8 | 0.7262 | 2 (rank 1→2, 6→7) |
| `only.participants` | 6/8 | 7/8 | 0.8125 | 6/8 | 0.7917 | 0 |
| `only.related` | 6/8 | 7/8 | 0.8125 | 6/8 | 0.7763 | 1 (rank 6→23) |
| `adaptive.teaching` (separate pool, `0.35`) | 7/8 | 7/8 | 0.8776 | 5/8 | 0.7222 | 2 (rank 1→2, 6→8) |
| `all` | 8/8 | 8/8 | 1.0000 | 5/8 | 0.7143 | 2 (rank 1→2, 6→21) |

`only.teaching` (joint pool) delivered the cleanest gain on unseen queries (lifting `analects.05.10` from unranked to rank 1, Annotated Hit@3 `8/8`, MRR `0.9375`) without hurting unannotated Hit@1 (`6/8`, zero top-5 regressions). By contrast, scoring the 20-passage `teaching` pool separately (`adaptive.teaching`) degraded both slices because RRF over a small pool always assigns rank 1 to whichever pilot passage is least unrelated, giving irrelevant pilot passages an unconditional boost. Likewise, `only.question` and `only.related` introduced partial-coverage crowding regressions on unannotated controls (`analects.04.12` rank `1→2`, `analects.06.20` rank `6→23`). Keep joint-pool `teaching` as the candidate field and expand uniformly across all 502 passages (9A.5) before indexing additional fields.

## Adaptive evidence depth

The [paired benchmark](../scripts/benchmark_adaptive_retrieval.py) uses one ranking per question from the offline annotation pilot. It submits the first ID and the first three IDs separately through the private answer route, with no reference labels in either request. The adaptive policy keeps the first verified answer. Only an `insufficient_evidence` result permits one additional attempt using the three IDs. HTTP failures stop the experiment. A wrong but accepted answer cannot trigger another attempt.

Run from the repository root in the configured semantic environment with the private Ollama tunnel available.

```powershell
$env:MUSHROOM_ZI_OLLAMA_PORT = '21434'
.venv/semantic/Scripts/python.exe -X utf8 scripts/benchmark_adaptive_retrieval.py
```

The [original set](../evaluations/open-inference.json) contains eight supported and four unsupported questions. The [additional bilingual set](../evaluations/adaptive-retrieval.json) contains four supported questions about passages outside the 20-passage pilot and four questions asking for unavailable details. These labels are provisional. A supported answer must cite the target and quote the required clause. Unsupported questions must receive a refusal. This score does not establish the quality of every explanation.

Each policy uses the same measured responses, so a comparison cannot benefit from sampling a third draft. Adaptive time includes one retrieval and the duration of each attempted answer. One attempt may include both generation and review. The one-passage request runs first and may include a model cold start. Timings are diagnostic. This experiment varies evidence depth after ranking, separately from the earlier `adaptive.teaching` ranking experiment.

### Paired results on Qwen3 8B

The pilot used BGE-M3 on the local CPU and Ollama `qwen3:8b` (digest prefix `500a1f067a9f`) over the private SSH tunnel. The reader and the production retrieval configuration were unchanged.

| Policy | Original | Additional | Supported passes | Correct refusals | Attempts | Median seconds |
|---|---:|---:|---:|---:|---:|---:|
| First passage | 11/12 | 6/8 | 9/12 | 8/8 | 20 | 3.65 |
| First three | 10/12 | 6/8 | 8/12 | 8/8 | 20 | 3.17 |
| First, then three on refusal | 12/12 | 6/8 | 10/12 | 8/8 | 31 | 3.88 |

The fallback recovered 13.23 at rank three. Starting with one passage avoided a wrong citation of 15.24 for the workplace case targeting 6.30 and a refusal on the eclipse case targeting 19.21. Of 11 wider attempts, eight repeated correct refusals and two still lacked the expected passage. All gains were on known cases. Keep this policy experimental given the extra calls and the tie on new questions.

The missing references were 2.4 (age of freedom from perplexity) and 15.23 (judging words separately from the speaker). A separate pinned check recovered 2.4. For 15.23, the model quoted the correct text but the reviewer identified the subject 君子 as the speaker. The speaker check correctly withheld that draft. The later [subject and speaker experiment](ai-system.md#subject-and-speaker-experiment) addresses this confusion.

## Historical baseline

At Git revision `758cc67` the ten English and Traditional Chinese queries scored Hit@5 **0.90** and MRR **0.8283**. “Study and practice” ranked 1.1 twelfth. Extra prose in its earlier English record may contribute. The Windows export contained 1,072 search records at 543,433 raw bytes and 977 passage pages. Build byte counts can vary by line endings.

The same revision passed 58 Python and 16 Node tests, lint and the production build. The [migration inspection](corpus-source-migration.md#existing-corpus-and-setup) records the subsequent path repair.

## Active Legge fixture

The ten-query fixture uses five English phrases from Legge and keeps the five Traditional Chinese anchors. Python and browser TF-IDF agree on rank 1 for every case, with Hit@5 **1.0** and MRR **1.0**. These are smoke-test results on revised queries. A broader comparison of relevance across editions needs a shared evaluation set. The reconciled export has 1,099 records across 502 passages.

## Reconciled corpus check

All 502 passages have a Chinese original and an English Legge translation. The other records are two variants and 93 scholarly notes. The CPU run reused 1,069 cached vectors and encoded 30 new texts. The earlier benchmark tables below describe the 489-passage release.

| Method | Held-out Hit@5 | Paraphrase Hit@5 |
| --- | ---: | ---: |
| TF-IDF | 23/24 | 3/12 |
| BM25 | 20/24 | 3/12 |
| BGE-M3 | 20/24 | 7/12 |
| BM25 + BGE-M3 | 23/24 | 8/12 |

On the eight answerable questions, fusion recovered six targets at three passages and seven at five or ten. Reranking recovered seven at each cutoff. The missed 1.16 was still 34th. These checks cover retrieval only.

## Phase 3 bilingual benchmark

Run `python scripts/benchmark_search.py --rounds 100` from the repository root. The initial run used 1,073 publishable evidence records across 489 passages, with the same tokenizer, best evidence per passage, and passage-ID tie break. The runner fingerprints the evidence and emits every ranked target and top-five result set. The [benchmark fixture](../scripts/fixtures/bilingual-search-benchmark.json) has 10 tuning queries, 24 held-out queries with disjoint target passages, and six separate coverage diagnostics. The labels were assembled for this benchmark and measure whether each query retrieves its intended passage.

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

## Private answer check

The [optional retrieval worker](api-reference.md#optional-retrieval-worker) ran each [open-ended question](../evaluations/open-inference.json) with its language and no passage ID. FastAPI ran in process with the CPU index on the operator machine. Qwen3 8B ran over SSH on the inference host. No expected citations or supporting clauses entered the prompt.

| Check | Result |
| --- | --- |
| Expected passage among three candidates | 6/8 answerable questions |
| Expected citation and supporting substring when retrieved | 6/6 |
| Abstention on unsupported questions | 4/4 |
| Selected controls for 1.16 and 6.30 | 2/2 |

The model abstained on both retrieval misses. For 1.16 the candidates were 7.28, 12.21 and 1.4. For 19.21 they were 4.7, 20.1 and 14.42. A separate short-form probe, “Must harmony mean agreement?”, returned insufficient evidence even though the longer fixture question yielded 13.23. These checks measure evidence selection and quoting. Explanations still need human review.

Ollama reported all 5,586,592,726 model bytes in VRAM. A loaded GPU sample showed 2,460 MiB free. This run did not measure peak usage or GPU co-location with BGE-M3.

### Candidate depth and answer quality

Run `.venv/semantic/Scripts/python.exe scripts/benchmark_answer_retrieval.py` from the repository root with both pinned models available. Only the eight questions with a reference passage enter this retrieval comparison. Reranking scores the first 20 fused evidence records before grouping. Times cover retrieval on CPU and exclude model loading and answer generation. The same ordering supplies all three cutoffs.

| Method | Hit@3 | Hit@5 | Hit@10 | Median retrieval |
| --- | ---: | ---: | ---: | ---: |
| BM25 + BGE-M3 | 6/8 | 7/8 | 7/8 | 0.117 s |
| With reranking | 7/8 | 7/8 | 7/8 | 9.31 s |

Passage 19.21 moved from fourth to first with reranking. Passage 1.16 ranked 34th after grouping and fell outside the reranker input. These are eight diagnostic cases from one run.

In a separate five-passage Qwen run without reranking, seven answers cited the expected passage and included the expected clause. All four unsupported questions received abstentions. However, the model cited 7.22 for the question targeting 1.16 where the three-passage run had abstained. It also attributed the eclipse analogy to the exemplary person despite 19.21 naming Zigong as speaker. Keep three passages by default pending review of claim support and speaker attribution.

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

pgvector 0.8.2 matched the in-memory top five on all 42 queries. Its median 48.54 ms includes the local round trip, fetching scores for all 1,073 evidence rows, and grouping passages in Python. The benchmark uses exact cosine and a temporary table.

## Phase 5 local hybrid benchmark

After the Phase 4 setup, run the following command twice to populate and verify the local SQLite cache.

```powershell
.venv/semantic/Scripts/python.exe scripts/benchmark_semantic_search.py --model-dir .venv/semantic-assets/model --cache .venv/semantic-assets/documents.sqlite --rounds 3
```

The cache keys normalized document vectors by exact text and encoder fingerprint. Each run selects the current publishable records before looking up vectors. Preparing 1,073 records took 135.19 s on the first run and 0.088 s with all vectors reused. Dense rankings matched across all 42 queries. Model loading and query encoding remain separate costs. The cache stays under the ignored virtual environment and is independent of pgvector.

Each ranker contributes up to 30 evidence records to equal-weight reciprocal rank fusion with k=60. BM25 uses k1=1.2 and b=0.25. Only identical evidence records accumulate contributions. The best record determines the passage score. Results count queries with a relevant passage in the first five.

| Ranker | Held out / 24 | Paraphrases / 12 | Diagnostics / 6 | Median ms | p95 ms |
|---|---:|---:|---:|---:|---:|
| TF-IDF | 23 | 3 | 3 | 1.53 | 2.64 |
| BM25 | 20 | 3 | 3 | 1.50 | 2.61 |
| BGE-M3 | 20 | 7 | 4 | 61.13 | 89.13 |
| TF-IDF + BM25 | 22 | 4 | 3 | 2.62 | 4.78 |
| TF-IDF + BGE-M3 | 22 | 8 | 4 | 62.53 | 90.36 |
| BM25 + BGE-M3 | 23 | 8 | 4 | 62.77 | 90.27 |
| All three | 23 | 6 | 4 | 64.16 | 90.87 |

Warm CPU timings cover three rounds of the 36 non-diagnostic queries. Dense fusion estimates include the same measured single-query encoding time added to each combination's retrieval and fusion time. BM25 + BGE-M3 matched TF-IDF's held-out coverage and gained five paraphrases. Keep TF-IDF in the reader pending broader independent evaluation and latency review.

### Metadata filters and shortlist diagnostics

Append `--book 1 --language en --kind translation` to the hybrid benchmark command to restrict the search to the 16 English translations in Book 1. Repeat a flag to accept any of its values. Different flags must all match. Books range from 1 to 20. Evidence languages are `zh`, `zh-Hans`, `zh-Latn-pinyin` and `en`. Kinds are `original`, `original_variant`, `translation` and `scholarly_interpretation`. Use `--theme learning` for exact passage tags. Few passages are tagged.

The benchmark filters publishable records before fitting lexical indexes or selecting vectors. Lexical statistics therefore reflect the selected subset. Empty selections return `no_matching_evidence`. Metrics retain all fixture queries, including excluded targets. Check `shortlist_diagnostics` for eligible counts and excluded targets before comparing runs.

On the unfiltered corpus, four of the 36 main queries lacked a relevant passage in the first 20 fused evidence records. Ranks below refer to the first relevant evidence record before passage grouping.

| Target | Query | BM25 rank | BGE-M3 rank | Fused rank |
|---|---|---:|---:|---:|
| 1.1 | study and practice | 312 | 19 | 36 |
| 5.27 | notice your own mistakes and hold yourself accountable | 237 | 24 | 45 |
| 7.8 | infer the remaining three corners from a single example | 17 | 74 | 33 |
| 20.3 | 听懂别人的话才能了解这个人 | 135 | 57 | Outside both top 30 lists |

The first three targets received a contribution from only one ranker. Increasing the reranking budget to 45 would include them, at additional CPU cost. Passage 20.3 requires a change to first-stage retrieval. The two pinyin diagnostic misses are reported separately.

### Local cross-encoder benchmark

Use the Phase 4 environment and cached corpus. Download the pinned [BGE reranker](https://huggingface.co/BAAI/bge-reranker-v2-m3/tree/953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e) once. The runner verifies the SHA-256 of the weights and loads both models locally on CPU.

```powershell
.venv/semantic/Scripts/hf.exe download BAAI/bge-reranker-v2-m3 --revision 953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e --local-dir .venv/semantic-assets/reranker config.json model.safetensors sentencepiece.bpe.model special_tokens_map.json tokenizer.json tokenizer_config.json
.venv/semantic/Scripts/python.exe scripts/benchmark_semantic_search.py --model-dir .venv/semantic-assets/model --cache .venv/semantic-assets/documents.sqlite --reranker-dir .venv/semantic-assets/reranker --rounds 3
```

The optional reranking pass compares the same 20 BM25 + BGE-M3 evidence records in fusion order (`fusion_top20`) and cross-encoder order (`reranked`). Both group records by passage after scoring. Ranks outside the shortlist count as misses. The runner measures one warm pass over the 36 held-out and paraphrase queries, separate from the three baseline timing rounds. End-to-end latency includes query encoding, retrieval, fusion, reranking and passage grouping.

| Query set | Fusion first | Reranked first | Top five, both | Fusion MRR | Reranked MRR |
|---|---:|---:|---:|---:|---:|
| Held out | 18/24 | 20/24 | 23/24 | 0.824 | 0.889 |
| Paraphrases | 5/12 | 8/12 | 8/12 | 0.520 | 0.679 |
| Diagnostics | 3/6 | 4/6 | 4/6 | 0.542 | 0.667 |

With eight CPU threads and batches of eight, median end-to-end latency was 6.38 s (p95 17.22 s), including 6.32 s median for reranking and grouping. The same run estimated 68.33 ms median for full BM25 + BGE-M3 fusion alone (p95 88.87 ms). Four of the 36 main queries lacked the target in the shortlist. Reranking improved first-place accuracy without increasing top-five coverage. Keep it opt-in for local evaluation.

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
