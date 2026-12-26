# Retrieval and evaluation

**Current:** CPU/browser TF-IDF with passage-level best evidence. **Target:** versioned passage-evidence retrieval, measured additions and a preserved local fallback.

## Phase 9A structured passage pilot

**Benchmark status.** Every passage now has approved metadata. The first comparison since then found [no clear gain on fresh questions](#approved-notes-in-live-search). Earlier scores below predate the full annotation set. An exact topic excerpt or an opening speaker match alone cannot establish readiness.

### Source coverage

Run `.venv/phase8/Scripts/python.exe -X utf8 scripts/source_evidence.py` for an offline integrity check. It performs no retrieval or inference.

- [Draft topic labels](../content/annotations/source-themes.json) cover all 502 IDs. Each includes a verbatim Chinese cue. The cue is a locator for an editorial suggestion. Read the full passage to assess the theme. For example, 14.38 mentions seven people without identifying their action within the passage.
- The [source index](../scripts/source_evidence.py) joins each cue to its Chinese original and Legge translation ID. It finds matching opening formulas in 315 passages. Absence of a match leaves the opening unresolved. Later dialogue requires separate evidence.
- The [parallel excerpts](../content/annotations/legge-turns.json) align 861 segments across all 502 passages. Each excerpt must occur in order in that passage’s local Legge translation. Chinese offsets, speakers, addressees and reported speakers must match the annotation. The English evidence distinguishes named, contextual, reported and anonymous attributions. A match verifies the excerpt and recorded alignment, not the correctness of every interpretation.
- The default local editor shows 502 annotated records and zero source-only records. Draft scaffolding leaves absent teachings, questions and applications empty. It cannot approve an unresolved speaker or a missing teaching. Preserve the source IDs and review each new dialogue before indexing it.

The owner approved all 502 records on 2026-12-23. Since then 481 records have been rewritten ([Book 10](#book-10-rewrite), [other books](#plain-rewrite-of-the-other-books)) and approved again in bulk on 2026-12-25, without being read individually. Their `reviewNote` says so. The other 21 records are unchanged. At the first approval, 14.1, 16.12, 19.14, 19.15 and 20.1 had their speakers confirmed individually. Four (5.10, 12.7, 12.22 and 13.4) were decided one at a time. The other 493 were approved in bulk without being read individually, and their `reviewNote` says so. Treat them as authorized for use, not as checked readings. In 5.10 both sources distinguish the sleeping subject from the Master. In 12.7 Legge explicitly names the Master for both bare 曰 replies. In 12.22 Fan Chi reports the Master's earlier statement to Zixia, who then responds. In 13.4 Legge's gardening reply is passive and the Chinese reply uses bare 曰. The teacher's identity there remains contextual. The final remark follows Fan Chi's departure with no named addressee.

The [draft dataset](../content/annotations/analects-pilot.json) contains 502 passages with 657 explicitly marked turns, 143 contextual turns, eight reported turns, 11 anonymous turns and 42 narrative segments. The [validator](../scripts/passage_annotations.py) checks IDs, participants, markers, original text digests and exact ordered spans. Run from the repository root in the semantic environment.

```powershell
.venv/semantic/Scripts/python.exe -X utf8 scripts/passage_annotations.py
.venv/semantic/Scripts/python.exe -X utf8 scripts/source_evidence.py
```

### Book 1 review

All 16 passages of 學而 have bilingual draft teachings, suggested applications, questions, related passage IDs and Chinese evidence. The 20 turns have ordered excerpts from Legge. The applications are modern suggestions. Related passages are comparisons, not additional evidence for an attribution.

- In 1.10, Ziqin asks Zigong about 夫子. Legge gives “our master”. The proposed identity is contextual and `subjectTitle` applies only within this passage. The name 子貢 inside the question marker identifies the listener. The response starts at the next 子貢曰.
- In 1.15, Zigong cites the Book of Poetry in his second turn. The cited text belongs inside his turn. Confucius responds in the fourth turn.
- In 1.9, the translation supplies detail about mourning and sacrifices. In 1.12, Legge renders 和 as “natural ease”. Check the translation alongside the project reading before approving either summary.

### Book 2 review

All 24 passages of 為政 have detailed drafts with 36 turns aligned to Legge. The 20 newly added passages account for 32 turns. Supplied applications are modern examples. The draft notes distinguish translation choices and commentary from direct textual evidence.

- In 2.5, Meng Yizi receives the first answer. Confucius later quotes his own reply to Fan Chi. The words 樊遲御 describe who was driving. They do not give Fan Chi a speaking turn. Compare 2.6–2.8, where Meng Wubo, Ziyou and Zixia each receive a different answer about filial conduct.
- In 2.9, 囘 identifies the subject discussed. The local Muller comment connects Legge’s Hui to Yan Yuan. In 2.17, 由 is addressed directly. Compare the exchange with Zilu in 13.3. Neither single character is registered as a global name.
- In 2.18, 子張學干祿 describes Zizhang’s aim. His role as listener is inferred from context. In 2.19 the stored text reads 哀公聞曰, and Legge presents a question. The draft preserves the source spelling.
- In 2.21, both sources leave the questioner unnamed. The quotation introduced by 書云 belongs to the Master’s answer. An anonymous role records the lack of a name, while an unresolved speaker still needs identification or a reasoned editorial decision.

The independent and adaptive fixtures retain the original 20 passage IDs from `917db69` for their historical coverage groups. In particular, 2.4 and 2.18 now have drafts but belonged to the unannotated group when those fixtures were prepared. This preserves group membership only. The historical scores have not been rerun.

### Book 3 review

All 26 passages of 八佾 have bilingual drafts and 43 turns aligned to Legge. The draft notes flag interpretation choices, including the comparison in 3.5. Modern applications remain editorial suggestions.

- In 3.6, the name 冉有 identifies the listener. The reply 對 曰。不能 is contextual. Legge gives “He answered” after naming Zan Yu. In 3.8, neither version names the speaker of the follow-up 禮后乎. The draft assigns it to Zixia from the exchange.
- In 3.11, 指其掌 describes a gesture. In 3.12 the direct speech begins at 子曰. The anonymous markers 或問 and 或曰 also occur in this book.
- In 3.21 Legge includes the chestnut explanation in Zai Wo’s reply. Confucius comments afterward. In 3.22 Guan Zhong is the subject of discussion. Legge names the Master in the final reply where the Chinese has only 曰.
- In 3.24 the warden speaks twice. 從者見之 describes the introduction. The interview itself has no quoted dialogue. The title 夫子 is scoped to the passage.

### Books 4–20 review

The 419 additional drafts bring all 20 books to full draft coverage. Each entry has bilingual topic, teaching, application and question fields, at least two themes, Chinese evidence and a suggested comparison. Questions follow a topic-based template. Applications are contemporary examples. Links suggested by shared themes or subjects still need editorial review.

The editor accepts `unresolved` to find blocked passages, currently none, and `conflict` to find the two where Legge gives a different name. The table records the original questions. All are decided below.

| Passage | Evidence to review |
| --- | --- |
| 14.1 | Neither edition identifies the speaker beginning 克、伐、怨、欲. |
| 16.12 | The closing question 其斯之謂與 has no named speaker. |
| 19.14 and 19.15 | Chinese 子游曰 names Ziyou. Legge prints Tsze-hsia (Zixia). The archived Muller translation mapping gives Zi Lu. The [alignment review](legge-alignment-review.md) locates the source lines. Matching chapter numbers cannot resolve a name conflict. |
| 20.1 | Legge supplies T’ang for the declaration beginning 予小子履. The later quotation beginning 雖有周親 remains unnamed. |

Decisions by the owner, with outside sources for comparison:

- **14.1:** Yuan Xian (憲). The [*Shiji*](https://zh.wikisource.org/wiki/史記/卷067) introduces the line with 子思曰, his courtesy name. The [Xing Bing subcommentary](https://zh.wikisource.org/zh-hant/論語注疏_(四庫全書本)/卷14) also has him ask again.
- **20.1:** King Wu. [*Mozi*](https://zh.wikisource.org/wiki/墨子/兼愛中) gives him a close variant, and the [subcommentary](https://zh.wikisource.org/zh-hant/論語注疏_(四庫全書本)/卷20) calls it his address to the troops. The older note it explains reads a general statement.
- **19.14 and 19.15:** Ziyou, as the authoritative Chinese names him. A `conflict` with Legge may be resolved only by an explicit Chinese marker.
- **16.12:** Confucius for the closing question, with the preceding account left as narration. [Zhu Xi](https://zh.wikisource.org/zh-hant/四書大全_(四庫全書本)/論語集註大全卷16) suspects that 孔子曰 dropped out of the chapter. This is a conjecture about the text, so the turn stays contextual.

Review wording separately from speaker identity. Examples include 不亦不可乎 in 6.2, a damaged token in 9.12, 千乘 versus Legge’s ten thousand in 11.24, 擧爾所不知 in 13.2, the repeated 邦有道 in 15.7 and 岗 in 16.7. Preserve the edition bytes. In 14.38 both sources give seven without identifying the people or action. The neighboring passage is a comparison only.

The editor uses `narration` for descriptions without direct speech, including 36 wholly narrative passages. In 10.11 the question about injuries and the observation about horses occupy separate spans. An `embeddedQuote` marks an excerpt inside a larger turn, as in Boyu’s account in 16.13. In 17.3 and 17.7 a disciple quotes the Master before the Master answers. Automated single-speaker verification abstains on narrative, reported and marked mixed spans.

### Phase 9B metadata audit

The first pass checked all 502 IDs against the local Chinese text and Legge translation. It checked theme coverage, speaker names, evidence spans and links. Interpretation still requires editorial review. The audit preceded the bulk approval described under source coverage.

| Check | Result |
| --- | --- |
| Source themes | Every original topic appears in the detailed themes. The primary editorial theme can differ. For example, 2.3 covers punishment as one approach to government. |
| Chinese support | 918 supporting excerpts. In 12.2 the question 仲弓問仁 is followed by the concrete instruction 己所不欲、勿施於人. |
| English support | 688 named, 110 contextual, 42 narrative, 11 anonymous, eight reported and two conflicting segments. These describe the English evidence independently of the Chinese attribution. |
| Cross-references | 606 directed links. In 6.3 and 11.7 the questioners differ but both answers identify Yan Hui. Only 6.3 specifies not displacing anger or repeating mistakes. |
| Quotations | 24 turns mark an embedded excerpt. In 1.15 Zigong cites a poem. His role in the exchange does not establish authorship of the verse. |

The offline check requires a recorded name or role within each English excerpt labeled `named`. A name match cannot establish who spoke on its own. Short names and titles such as Yu or “the duke” need the surrounding conversation. Do not add ambiguous forms as global aliases. For 5.2 Legge uses a pronoun for the speaker even though the Chinese has 子謂.

Check translation differences before promotion. In 9.8 the local Muller commentary and Legge attach 空空如也 to different people. In 14.12 Legge reads 久要 as a longstanding agreement while the commentary also discusses endurance in hardship. The teaching identifies the reading it follows. In 8.5 the commentary suggests a possible friend without naming him in either base text. The draft leaves him unnamed.

### Editorial contract

- All 502 records link a bilingual event or situation to verbatim evidence and an optional named subject. The subject may differ from the speaker or addressee. The event and subject aliases form the last experimental ranking stage. Evidence snippets are for checking the teaching against the original. Unreviewed scaffold entries can omit this information.
- Review 5.10 for the distinction between Zai Yu and the speaker, 12.07 for implied speakers, 12.22 for Fan Chi quoting Confucius to Zixia, and 13.04 for the change of audience after Fan Chi leaves. The original text is unchanged, including unusual characters in 12.22.

- Look up the original edition and citation through the passage ID in `content/books/analects`. The digest covers the exact original text. Offsets are zero-based Unicode code points with an exclusive end, including punctuation and spaces. Narration between turns may be omitted. Turn text can include the introducing words and reported speech.
- A speaker ID names the outer speaker, while the addressee is a proposed audience and may be null. Check the longest matching alias first. In 12.07, the last two replies begin with bare 曰. Their attribution to Confucius depends on context. In 12.22, Fan Chi reports an earlier reply to Zixia. The nested words require separate review before automated attribution.
- The first theme is primary. Other themes, teaching summaries, applications, possible questions and links are editorial suggestions. A relationship expresses topical proximity without claiming agreement. No outside scholarship has been imported. All entries originated as AI drafts. Only records with an explicit editorial approval and provenance can enter the approved index. A valid span proves textual alignment only.
- Before promotion, compare each turn with the original and aligned Legge translation using [`scripts/review_annotations.py`](../scripts/review_annotations.py) (`--status`, `--show`, `--decide`, or `--serve`). The `--serve` page accepts requests only from itself, so another open website cannot record a decision. Record `reviewedBy`, `reviewedAt`, and any `reviewNote`. Each approval also stores `approvedSha256`, a digest of the approved content. A later edit cancels the approval for search and speaker checks until the entry is approved again. The validator rejects `approved` entries without attribution and rejects stale approval metadata on `draft` entries. Preserve unresolved cases. Keep evaluation questions and their relevance judgments outside the index.

### Retrieval results

The [benchmark](../scripts/benchmark_annotations.py) compares all 502 passages using BM25 and BGE-M3 fusion. Each step appends one search record per annotated passage. The historical table below used the initial 20 passages before the event stage. Each row includes all previous fields.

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

### Expanded bilingual evaluation

The [40 questions](../evaluations/evidence-holdout.json) were frozen before adding events and the three new passages. They cover 16 answerable topics in both languages and four unsupported topics in both languages. Half of the answerable topics have pilot annotations. The prompts and labels are AI drafts derived from the original edition. They need independent human review. The set is now diagnostic and should not be used to tune a release threshold.

Run `.venv/semantic/Scripts/python.exe -X utf8 scripts/benchmark_evidence.py --holdout` with the private model connected. Only the question and locale enter the answer request. Each supported success requires the intended ID and the required source phrase inside a validated citation. A successful refusal requires an unanswerable question. Neither metric certifies every claim in a generated explanation.

| Qwen3 8B with BGE-M3 and BM25 | Baseline | Expanded pilot |
|---|---:|---:|
| Target among top three | 24/32 | 29/32 |
| English supported citations | 9/16 | 12/16 |
| Chinese supported citations | 10/16 | 12/16 |
| Supported citations on annotated topics | 9/16 | 15/16 |
| Supported citations on other topics | 10/16 | 9/16 |
| Incorrect passage IDs | 3 | 1 |
| Unsupported requests refused | 8/8 | 8/8 |
| Median seconds per request | 3.63 | 4.22 |

The expanded pilot held 23 passages. `--policy annotated` now loads all 502, so a rerun will not reproduce this column. An additional replay of the source filter changed no decisions. An overlapping diagnostic run used the same server for part of the pilot, so repeat latency tests under isolated load. Cumulative top-three hits across baseline, themes, teaching, questions, relationships and events were 24, 23, 28, 27, 27 and 29. The remaining wrong citation answered the English question on emulating the worthy with 4.14 instead of 4.17. The Chinese 2.17 target fell outside the top three. Keep draft retrieval offline while checking coverage bias and alternate names.

### Automatic evidence verification experiment

With the semantic environment and private Ollama tunnel active, run `.venv/semantic/Scripts/python.exe -X utf8 scripts/benchmark_evidence.py`. This uses CPU BGE-M3, BM25 and Qwen3 8B. For each ranking the API sees the question and up to three originals. Only the scorer reads the target passage ID from the direct draft. The third policy replays the annotation-assisted responses with the [source check](ai-system.md#evidence-verification-pilot) so that generation is identical.

| Policy on 24 supported questions | Target in top three | Target cited | Other ID cited | Refused | Median seconds |
|---|---:|---:|---:|---:|---:|
| Hybrid retrieval | 21 | 16 | 0 | 8 | 4.105 |
| Hybrid with draft annotations | 22 | 19 | 0 | 5 | 4.479 |
| Annotations plus source check | 22 | 19 | 0 | 5 | 4.479 |

The three additional citations were the English questions about Yan Hui, Zai Yu and Fan Chi in the matched development set. Both rankings cited the target on five of six original questions and four of six new exchange questions. The source check caught errors in controlled drafts but had no incorrect automatic citations to reject here. These are passage IDs, not independent judgments of answer quality. Timing covers warm retrieval and API processing including SSH transport, plus the local replay check where applicable. Keep the default ranking and reviewer until a larger independently labeled set shows a gain.

### Approved notes in live search

[`benchmark_approved_notes.py`](../scripts/benchmark_approved_notes.py) runs the assistant's own BM25 and BGE-M3 search with and without the 502 approved teachings. It needs the semantic environment and no language model. The [32 fresh questions](../evaluations/approved-notes.json) cover 16 topics in both languages. They were written and committed before the first run, on passages no earlier fixture targets. Their wording is generated and awaits independent review.

| Target among the top three | Without notes | With notes |
|---|---:|---:|
| Fresh questions | 18/32 | 19/32 |
| Earlier questions on the original 20 notes | 40/52 | 48/52 |
| Earlier questions on other passages | 37/44 | 39/44 |

The fresh set gained three targets and lost two, so it shows no clear benefit. Most of the earlier gain comes from passages in the original pilot, which many earlier questions were written to test. The other 482 teachings are shorter, with a median of 11 English words against 15.5, and often omit the scene. The 10.11 teaching mentions injuries and horses but not the fire. So the notes stayed off until the [rewrites below](#plain-rewrite-of-the-other-books) improved unseen questions. The questions above are now diagnostic.

### Book 10 rewrite

The 20 Book 10 teachings now name the scene in plain English and Chinese. They were written from the original and Legge. The [80 questions](../evaluations/book-10-notes.json) came from `gemma2:9b-instruct-q4_K_M`, which saw only the passages. They were committed before the rewrite and read only after the measurement. Each version runs through the same live search.

| Target among the top three | No notes | Earlier notes | Rewritten notes |
|---|---:|---:|---:|
| Book 10, English | 35/40 | 35/40 | 36/40 |
| Book 10, Chinese | 26/40 | 28/40 | **37/40** |
| Book 10, target ranked first | 46/80 | 51/80 | **65/80** |
| All other question sets | 95/128 | 106/128 | 108/128 |

Against the earlier notes, 11 Book 10 questions entered the top three and one left. Elsewhere one earlier question left, when 10.2 moved above 1.1 for a question on visitors. The two gains elsewhere were both 10.11, whose earlier miss was known before the rewrite. The questions are literal and some of the Chinese is unnatural, so real readers may do worse. Measure drafts with `scripts/benchmark_approved_notes.py --drafts`. Add `--notes` for an earlier file.

The figures above predate the rewrite of the other books, after which Book 10 scores 70/80.

### Plain rewrite of the other books

A further 461 teachings now follow the Book 10 style. The original 20 pilot notes and 13.4 are unchanged. The [922 questions](../evaluations/plain-notes.json) again came from gemma2, one per language for 461 passages, and were not read before the measurement. It produced no usable question for 11.4. Identical or near-identical twins such as 1.3 and 17.16 count as equally correct.

| Target among the top three | No notes | Earlier notes | Rewritten notes |
|---|---:|---:|---:|
| English | 271/461 | 293/461 | **312/461** |
| Chinese | 217/461 | 228/461 | **290/461** |
| Both, target ranked first | 343/922 | 365/922 | **469/922** |
| Hand-written fresh questions | 18/32 | 19/32 | **28/32** |
| All other question sets | 138/176 | 150/176 | 161/176 |

Against the earlier notes, 131 of the 922 questions entered the top three and 50 left. Books 1 and 2 fell from 52/70 to 40/70. Restoring their earlier notes gave only 41/70 and fewer first places, so the loss comes from competition with fuller notes elsewhere. Many generated questions are vague, such as what Confucius said about learning, and fit several passages. That lowers every column.

The fresh questions had been read before this rewrite, so treat that row as supporting evidence. The owner has approved the rewritten notes. The private retrieval worker uses them by default, together with [drafting with Legge](#drafting-with-legges-translation). Set `MUSHROOM_ZI_ANNOTATIONS_PATH=off` to turn both off. See [their effect on answers](#answers-with-the-approved-notes).

### Answers with the approved notes

[`benchmark_approved_answers.py`](../scripts/benchmark_approved_answers.py) sends 200 questions through the private answer route twice, with and without the notes. It needs the semantic environment and the Ollama tunnel. The [new questions](../evaluations/approved-answers.json) are 20 unanswerable ones and a seeded sample of 120 written by gemma2. The rest come from earlier sets.

| Qwen3 8B | Without notes | With notes |
|---|---:|---:|
| Right passage cited, of 164 answerable | 67 | **80** |
| Another passage cited, or the clause missing | 16 | 20 |
| Refused although answerable | 81 | 64 |
| Unanswerable questions refused, of 36 | **36** | 34 |

The notes gained 25 right citations and lost 12. A two-sided sign test gives p = 0.047, so treat the gain as likely, not settled. Median time was unchanged. A right citation does not certify the explanation, and some explanations with right citations are inaccurate.

Both false answers name the river in 9.17, in English and Chinese. The original says only 川上. In Chinese, Qwen invented 濟水 and the reviewer approved it. Without the notes the reviewer rejected similar drafts for the same passage. The result repeated in a second run. The notes do not mention a river name, so the weakness is in the review of invented details. The later [invented detail check](ai-system.md#invented-detail-experiment) withholds the Chinese answer. The English one remains.

The first run ended after 184 questions on a temporary 503. The remaining 16 were run separately with the same code.

### Drafting with Legge's translation

Qwen drafted answers from the classical Chinese alone and often gave up even with the right passage in hand. This experiment also gives the draft step James Legge's English for each of the three passages. The quote must still come from the Chinese, and the server rejects any quote that does not.

The [184 questions](../evaluations/translated-drafts.json) were committed before the prompt was written: 160 sampled from passages the comparison above did not use, and 24 unanswerable. The prompt was not changed after a development run on 80 older questions. Run it with `scripts/benchmark_approved_answers.py --translations`, and add `--notes` for the last two columns.

| Qwen3 8B | Neither | Legge only | Notes only | Notes and Legge |
|---|---:|---:|---:|---:|
| Right passage cited, of 160 answerable | 47 | 52 | 66 | **75** |
| Another passage cited | 23 | 33 | 24 | 23 |
| Refused although answerable | 90 | 75 | 70 | 62 |
| Unanswerable questions refused, of 24 | 24 | 23 | 23 | 22 |
| Median seconds | 3.5 | 4.5 | 4.3 | 4.6 |

Together they gained 33 right citations and lost 5 (two-sided sign test, p < 0.001). Legge's own share is less certain: 16 gained and 7 lost on top of the notes (p = 0.09), 10 and 5 without them (p = 0.30). Without the notes it also led Qwen to cite ten more other passages, because search more often misses the right one. On one reading, about 6 of the 14 new ones still answer their question fairly, as many questions are vague. So the app passes Legge to the draft step only when the approved notes are on. That rule was chosen after seeing these results.

With both on, the two answers to unanswerable questions say that the passage does not give the detail. They invent nothing but should be refusals. A right citation does not certify the explanation. Questions were generated from the passages and Legge's English, so real readers may see a different gain. Most of the gain is in Chinese (19 to 35 of 80, against 28 to 40 of 80 in English).

The owner then turned both on by default in the private retrieval worker. Two smaller checks of that setting:

- **Passage already chosen by the reader:** on 40 of the questions, 32 were answered without the notes and Legge and 30 with them. That is too close to call, so the gain comes from search, not from questions about an open passage.
- **Follow-up questions:** in five two-turn chats, one follow-up was answered without them and none with them. Follow-ups are weak either way and need their own work.

### Candidate depth and answer quality

The adaptive benchmark separates an answer citing a different passage (`wrongCitations`) from one citing the target without the required supporting clause (`missingSupport`). Both fail the supported question. A refusal counts toward neither citation error.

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
