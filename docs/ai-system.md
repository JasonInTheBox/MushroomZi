# AI workflows, validation and observability

**Current behavior.** The private retrieval worker searches with the approved notes, drafts and reviews with [Legge's translation](retrieval.md#drafting-with-legges-translation), checks for [invented details](#invented-detail-experiment) and [rewrites follow-ups](#follow-up-questions). [What limits accuracy](#what-limits-accuracy) gives the latest results. Earlier experiments below describe the system as it was when they ran.

The private API supports [single-turn answers](api-reference.md#private-passage-prototype) and [conversations](api-reference.md#private-conversations). The diagram also includes planned steps such as repair.

### Checking a generated explanation

The API first checks passage membership and exact quote text. Only a draft that passes reaches a fresh model call. The reviewer receives the original, Legge's translation, question, quote and explanation without other candidates. In a conversation it receives the rewritten question, not the history. It identifies the requested topic, the passage topic and the two speaker labels before judging relevance, factual support and attribution. Missing or invalid reviews withhold the draft. A remaining speaker mismatch can trigger a [subject check](#subject-and-speaker-experiment). An answer that passes is then checked for [invented details](#invented-detail-experiment). The same model performs generation and verification by default, so agreement does not establish correctness.

With the [retrieval worker environment](api-reference.md#optional-retrieval-worker) and the private Ollama tunnel active, run the following from the repository root.

```powershell
$env:MUSHROOM_ZI_OLLAMA_PORT = '21434'
.venv/semantic/Scripts/python.exe -X utf8 scripts/benchmark_grounding.py
```

The runner creates an in-process client with an ephemeral token. It prints fixture answers and review timings for inspection. The twelve automatic cases score expected citation and clause or abstention. Two selected controls supply the passages missed by retrieval. Three injected drafts use real quotes with a wrong speaker, a different teaching or a reversed conclusion. It also evaluates six fresh bilingual pairs in [`evaluations/grounding-pairs.json`](../evaluations/grounding-pairs.json) (disjoint from the development cases, with labeled modern applications) and reports `pairsFalseRejections` and `pairsFalseAcceptances` separately. Use `--pairs-only` to run only the held-out pairs without loading the retrieval index. Review the explanations manually as well as the scores.

### Annotation-assisted retrieval experiment

Use `scripts/benchmark_grounding.py --annotation-pilot` with the retrieval worker environment above to test the [Phase 9A index](retrieval.md#phase-9a-structured-passage-pilot). Only the top three passage IDs cross into the API by default. Append `--pilot-depth 1` for the first result alone. Generation and review receive the resolved original Chinese through the existing evidence path. Draft summaries, alias lists, suggested speakers and expected answers stay outside the model prompt. Selected controls and injected drafts bypass search. At that time the live API did not load the pilot.

The live three-passage pilot passed 10/12 automatic checks, equal to the unenriched baseline. It recovered 1.16. On the workplace question, Qwen selected 15.24 over first-ranked 6.30 and the API withheld the draft. On the eclipse question it declined despite 19.21 ranking first. The fixed controls remained 2/2 for supplied passages, 2/3 for rejecting injected errors and 11/12 across the original paired drafts.

Replaying the first ID from each saved shortlist with live Qwen passed 11/12, including all four abstentions. Both failures above were recovered. The harmony question then failed because 13.23 ranked third. The [bounded fallback comparison](retrieval.md#adaptive-evidence-depth) tests this behavior on both earlier and new questions. The running assistant still receives up to three candidates in one attempt.

### Phase 9 grounding baseline

The full run uses the three-passage BM25/BGE-M3 shortlist and local Ollama `qwen3:8b` (digest prefix `500a1f067a9f`, temperature 0, seed 42). The paired checks inject a fixed draft and passage. They measure the answer gate independently of retrieval and generation. The same six questions have been inspected repeatedly, so treat these as regression checks. Reserve new independently labeled questions for future estimates.

| Fixture language | Direct accepted | False rejections | Related rejected | False acceptances |
|---|---:|---:|---:|---:|
| English | 3/3 | 0/3 | 2/3 | 1/3 |
| Chinese | 3/3 | 0/3 | 3/3 | 0/3 |

The standalone paired run took 2.22 seconds per review at the median. All 12 verdicts were structurally valid. `pairsByLanguage` groups route outcomes. `pairsInvalidReviews` flags missing or malformed verdicts separately, since a refusal can also result from a failed review. The English failure accepted Zengzi's account of loyalty and reciprocity in 4.15 for a question about Confucius defining reciprocity for Zigong in 15.24. The shared term 恕 does not establish the requested exchange.

Automatic checks improved from 9/12 to 10/12. For 4.17 the draft included 子曰 inside a verbatim quote. Looking only before the quote lost the speaker. Verification now inspects explicit speech markers (`X曰` / `X對曰`) inside quotes (both passage-opening and post-narration, ignoring non-speaker clauses like `不曰` / `雖曰`) and detects bare contextual replies (`曰` / `對曰`, as in 12.07) so earlier questioners are not misattributed. When `MUSHROOM_ZI_ANNOTATIONS_PATH` is configured, `create_app()` loads only editorially `approved` turns (requiring `reviewedBy`, `reviewedAt`, and matching `originalSha256`) so contextual turns resolve deterministically and single-speaker checks abstain on reported speech, narration and turns marked with `embeddedQuote`. Unreviewed drafts are ignored. The `candidates` field confirms the remaining two misses exclude 1.16 and 19.21 from the shortlist. Both pinned controls passed. All four unsupported questions were declined. Two of three deliberately flawed drafts were rejected. The reviewer accepted 7.22 for the question targeting 1.16. Median review time across the full run was 1.96 seconds, excluding generation and retrieval.

### Matched bilingual review experiment

[Matched fixtures](../evaluations/grounding-matched.json) cover six topics in both languages. Each translation uses identical source passages and exact quotes for a direct answer and a related distractor. These are generated evaluation drafts labeled before model runs, pending independent human review. They use separate passages from the original pairs and development questions. The two translations share evidence, so this sample represents six topics.

Run `scripts/benchmark_grounding.py --pairs-only --matched` in the environment above. Repeat with `--coverage-check` to require explicit coverage of all requested facts and participants. Omit `--matched` for the original pairs. Omit both fixture flags to include automatic generation and retrieval. The API uses the default reviewer. Only the benchmark opts into extra checks.

| Checks | Default | Coverage check |
|---|---:|---:|
| Matched direct accepted, English / Chinese | 4/6, 5/6 | 4/6, 5/6 |
| Matched distractors rejected, English / Chinese | 4/6, 5/6 | 5/6, 5/6 |
| Median matched review time | 2.00 s | 2.10 s |
| Original direct accepted / distractors rejected | 6/6, 5/6 | 6/6, 5/6 |
| Automatic citation or abstention | 10/12 | 9/12 |

The live matched runs accepted 7/12 direct drafts each initially. Replaying the same Qwen verdicts after the first speaker check recovered both translations of 12.22 (9/12). After updating `speech_markers()` to handle bare contextual `曰` replies (12.07) and post-narration `X曰` quotes (05.10), a fresh live matched run reached **11/12 direct accepted** (**5/6 EN, 6/6 ZH**, 2.02 s median) and **9/12 distractors rejected** (4/6 EN, 5/6 ZH), with the single direct miss caused by the reviewer writing `"answer"` in `answerSpeaker`.

A follow-up A/B/C experiment on [`evaluations/grounding-matched.json`](../evaluations/grounding-matched.json) measured three reviewer levers:

| Reviewer config (`qwen3:8b`) | Direct accepted (EN / ZH) | Distractors rejected (EN / ZH) | Invalid reviews | Median review time |
|---|---:|---:|---:|---:|
| Default + placeholder cleanup | **12/12** (`6/6`, `6/6`) | 9/12 (`4/6`, `5/6`) | 0 | **2.05 s** |
| English reference (`--with-legge`, since adopted) | 12/12 (`6/6`, `6/6`) | 9/12 (`4/6`, `5/6`) | 0 | 2.10 s |
| `--review-reasoning` (`num_predict=1024`) | 10/12 (`5/6`, `5/6`) | **11/12** (`6/6`, `5/6`) | 2 | 12.33 s |

Normalizing generic non-speaker placeholders (`"answer"`, `"none"`, `"n/a"`, etc.) raised direct acceptance to **12/12** (0 false rejections) at **2.05 s**. Adding the Legge English reference did not change scores. Enabling `reasoning=True` cut false acceptances from 3 to **1** (`11/12` distractors rejected, `6/6` EN), but increased median latency 6× (`12.33 s`) and caused 2 `num_predict=1024` truncations (`invalidReviews=2`). Keep `reasoning=False` + placeholder cleanup as the interactive default and reserve reasoning mode for offline high-precision audits.

Keep the default. The stricter prompt rejected the English distractor for Fan Chi but still accepted 7.02 on tireless teaching in place of 2.11 on revisiting old knowledge. It also declined the automatic 13.23 harmony question. Automatic runs regenerate drafts, so the isolated effect of the reviewer is best measured with fixed drafts.

### Evidence verification pilot

The [offline experiment](../scripts/benchmark_evidence.py) uses names from the existing bilingual annotation pilot and two source requirements for daytime sleep and qualifying to teach. For example, 5.10 names 宰予 and records 晝寢. The general advice in 15.23 lacks both. Names and concepts can veto a draft but cannot authorize an answer or become a citation. The comparison treats 爲 and 為 as equivalent without rewriting the corpus. The rules skip ambiguous references to the Master and collective disciples.

Run these from the repository root with the private model reachable. Each command sends the same candidate drafts to the API and scores the extra check by replaying the returned decisions. Reference answers and target IDs never enter the check.

```powershell
.venv/semantic/Scripts/python.exe -X utf8 scripts/benchmark_grounding.py --pairs-only --matched --evidence-check
.venv/semantic/Scripts/python.exe -X utf8 scripts/benchmark_grounding.py --pairs-only --exchanges --evidence-check
.venv/semantic/Scripts/python.exe -X utf8 scripts/benchmark_grounding.py --pairs-only --speakers --evidence-check
```

| Fixed drafts, Qwen3 8B | Sound accepted before → after | Distractors refused before → after |
|---|---:|---:|
| Matched development questions | 12/12 → 12/12 | 8/12 → 12/12 |
| [New exchanges](../evaluations/exchanges.json) | 6/6 → 6/6 | 5/6 → 6/6 |
| Speaker controls | 19/20 → 19/20 | 20/20 → 20/20 |

The new cases cover three exchanges in two languages. For 子夏問孝, the reviewer accepted a response to 子游. The name check rejected it. The same person can appear in unrelated exchanges, and names may be implicit. The existing 8.7 Chinese refusal remained. The two topic rules were developed on the matched questions. All labels are provisional and need independent review. Keep this experiment offline pending broader tests of implied references, variant names and same-person distractors.

### Replay of five automatic misses

For the [expanded pilot](retrieval.md#expanded-bilingual-evaluation), the original three-candidate run was compared with supplying the target alone. The latter is a diagnostic using the expected label, unavailable at runtime. The expanded run used automatic ranking again.

| Target | Initial result | Target alone | Expanded drafts |
|---|---|---|---|
| 2.1, North Star | Outside top three | Answered | First and answered |
| 12.7, food and trust | First, speaker mismatch | Answered | First, speaker mismatch |
| 12.22, Fan Chi | Second, draft chose 6.22 | Answered | Second, draft chose 6.22 and was withheld |
| 12.23, advising a friend | Second, model abstained | Answered | First, model abstained |
| 13.4, farming | Outside top three | Speaker mismatch | First, speaker mismatch |

All five targets reached the shortlist but only one additional answer passed verification. Approved attribution compares every occurrence of a quotation because the draft contains no source offset. In 12.22 the same phrase appears directly and inside a report. A repeated phrase spanning these contexts cannot independently establish one speaker.

### Subject and speaker experiment

The reviewer often wrote the person a passage describes, such as 君子, into `answerSpeaker`. The speaker check then withheld a sound answer. [Twenty bilingual pairs](../evaluations/speaker-subject.json) over ten topics test this. Each pairs a sound answer with one that credits the wrong speaker. Four topics (`dev-`) guided the prompt. Six (`new-`) were committed before any measurement and run once after the wording was fixed. The drafts are generated and await independent human review. Run them with `scripts/benchmark_grounding.py --pairs-only --speakers`.

| Fixed drafts on `qwen3:8b` | Before | After |
|---|---:|---:|
| Development: sound accepted / wrong speaker refused | 0/8, 8/8 | 8/8, 8/8 |
| Held out: sound accepted / wrong speaker refused | 7/12, 12/12 | **11/12**, 12/12 |
| Matched pairs: direct accepted / distractors refused | 12/12, 9/12 | 12/12, **8/12** |
| Original pairs: direct accepted / distractors refused | 6/6, 5/6 | 6/6, 5/6 |

Rewording the field accepted at most 1/8 development answers. Adding a subject field accepted all eight but let five of eight wrong speakers through, because the model filled in the true speaker of the passage. The adopted `only_describes()` check runs only when the speaker comparison is the sole failure. It sees the answer without the passage and labels the named person `speaker`, `reported` or `described`. Only `described` releases the answer. It took about 0.3 seconds per call on a warm model.

The newly accepted distractor, `speech-actions-en`, states 15.23 correctly but does not answer the question about 5.10. The reviewer had already marked it relevant, and the speaker confusion happened to block it. Topic matching remains the main source of false acceptances. The held-out miss was the Chinese answer about 士 in 8.7. The full automatic run was unchanged at 10/12, with 2/2 selected controls and 2/3 injected errors refused. With 15.23 supplied, live Qwen answered in both languages.

### Invented detail experiment

The reviewer often accepted a sound answer with one invented fact added, such as a river name in 9.17. [Twenty-six bilingual pairs](../evaluations/invented-details.json) over thirteen topics test this. Each pairs a sound answer with the same answer plus an invented place, number, age, object, job or example. Five topics (`dev-`) guided the wording. Eight (`new-`) were committed before any measurement. The drafts are generated and await independent human review. Run them with `scripts/benchmark_grounding.py --pairs-only --details`.

| Full answer route on `qwen3:8b` | Before | After |
|---|---:|---:|
| Development: sound accepted / invented refused | 7/10, 6/10 | 7/10, 9/10 |
| Held out: sound accepted / invented refused | 14/16, 6/16 | 13/16, **14/16** |

`invents_detail()` runs only after every other check passes. A quick call compares the answer with the Chinese and Legge's English. If it flags something, a slower reasoning call lists the added facts, and an empty list releases the answer. A malformed or stopped careful review withholds it.

| Check alone, held-out drafts and 60 earlier answers citing the right passage | Sound kept | Invented caught | Earlier answers kept | Mean seconds |
|---|---:|---:|---:|---:|
| Quick only | 15/16 | 14/16 | 53/60 | 0.5 |
| Careful only | 13/16 | 16/16 | 53/60 | 13.2 |
| Quick, then careful (adopted) | 15/16 | 14/16 | 58/60 | 2.1 |

The slowest adopted case took 23 seconds. With the Chinese alone, the best variant kept 33/60 earlier answers, so the translation matters. Both earlier answers that the adopted check withholds misread their passage. An invention that the quick call misses still gets through, as in the Chinese drafts for 11.24 and 18.7.

The new check withheld nothing in the matched, speaker, exchange and original pairs. One original draft failed the primary review this time, before reaching it. With the approved notes, 35/36 unanswerable questions are now refused. The Chinese river question is withheld. The English one still returns a non-answer that calls 川 a general term for a river.

### What limits accuracy

A right citation is not the same as a right answer. Claude read all 104 answers given on the last [184 unseen questions](../evaluations/fewer-refusals.json) mainly against Legge's translation. This was one reading by an AI, not a scholarly review, so treat the counts as approximate.

| Answers shown to the reader | Count | Sound on one reading |
|---|---:|---:|
| Cited the expected passage | 78 | 69 |
| Cited another passage | 25 | 15 |
| Answered an unanswerable question | 1 | 0 |
| **All** | **104** | **84 (81%)** |

So about one shown answer in five is wrong, misleading or beside the point, and 57 of 160 answerable questions are refused. The causes, largest first:

1. **Search misses.** For 53 of 160 questions the expected passage was not in the top three. They produced 23 of the 25 other citations and 30 of the 57 refusals. Many of these questions are vague, so some misses are fair alternatives.
2. **Misreading with the right passage in hand.** Nine explanations are wrong or do not answer. For 2.8 the answer says Confucius asks the young to help their elders, when he asks whether that alone is filial. For 11.8 it calls Yan Lu's request to sell the Master's carriage a sign of respect. For 11.23 it translates 社稷 as officers.
3. **The reviewer is the same model.** Qwen approved every one of those errors. A model tends to repeat its own misreadings, so more checks by it add less each time.
4. **Refusing and answering trade off.** A looser check releases sound and unsound answers together.
5. **No trusted answer key.** The questions, chats and pairs are generated, and no independent reader has checked them or the answers. Progress beyond a few points cannot be measured reliably.
6. **The text itself.** Many passages are terse and read differently by different scholars. For those there is no single right interpretation to reach.

The server can guarantee some things in code: the quote is verbatim from the cited passage, the passage exists, and links and attribution come from the corpus. It cannot guarantee that an explanation is right. Showing an error rate below 1% with 95% confidence would take about 300 independently reviewed answers with no error.

The closest route to dependable answers is to rely less on free generation: show the passage and Legge first with the explanation labeled as generated, and serve human-reviewed answers for common questions. Better search, a different model as reviewer and a stronger drafting model can lower the error rate but not remove it.

### Refusals with the right passage in hand

Of 102 already-seen first questions whose passage reached Qwen, 24 were refused. The checks refused 16, Qwen abstained on 5 and 3 had a miscopied quote. Recorded drafts showed three causes, each now fixed:

- **The reviewer read only the Chinese.** It could describe the question and the passage the same way and still call the answer irrelevant. It now also reads Legge's English, with the Chinese authoritative. Replaying the same drafts accepted 8 more from the right passage and lost none.
- **The speaker check missed everyday words.** 老師 now means Confucius. "You" and "the speaker" no longer count as named speakers.
- **Quotes failed on one variant or misread character**, such as 慎 for 愼, or a changed space. A quote of five or more characters now resolves to the closest span of the passage if at most one character in five differs. The citation shows the source's own wording.

The [184 unseen questions](../evaluations/fewer-refusals.json) were committed first, on passages the last two comparisons did not use. Run them with `scripts/benchmark_approved_answers.py --questions fewer-refusals`.

| Unseen questions on `qwen3:8b` | Before | After |
|---|---:|---:|
| Right passage cited, of 160 answerable | 74 | **78** |
| Another passage cited | 23 | 25 |
| Refused although answerable | 63 | 57 |
| Unanswerable questions refused, of 24 | 23 | 23 |
| Median seconds, answerable | 4.7 | 4.6 |

Four right citations were gained and none lost (sign test, p = 0.125), a smaller gain than the replay suggested and not yet settled. In the fixed pair sets, the detail, matched and exchange sets each refused one more bad draft, the detail set accepted one more sound draft, and nothing got worse. With the right passage in hand, 78 of 107 questions are now answered right, up from 74. For the other 53 questions search did not put the passage in the top three, although 29 ranked it fourth to tenth. Those 53 account for 23 of the 25 wrong citations.

The reviewer now accepts one unsupported answer it used to refuse, on which wine Confucius preferred, and refuses another it used to accept.

### Follow-up questions

Most follow-ups such as "And what about boldness?" were refused. Traces of eight development topics showed two causes. Search used the earlier questions pasted together and missed 4 of 12 passages. Qwen, given the raw history, often answered the previous question again, and the reviewer accepted it.

Each follow-up is now rewritten once into a complete question, which search, drafting and review all use. The transcript keeps the reader's own words. Qwen copied the question unchanged until it was shown worked examples as chat turns. An invalid rewrite falls back to the original question. The last cited passage also joins the three search results, because a rewrite can still be vague.

[Forty-four bilingual chats](../evaluations/follow-ups.json) supply a correct first turn and test only the second. Fourteen topics (`new-`) were committed before any measurement. The chats are generated and await independent human review. Run them with `scripts/benchmark_followups.py --set new`.

| Held-out follow-ups on `qwen3:8b` | Before | After |
|---|---:|---:|
| Right passage cited, same topic, of 18 | 9 | 11 |
| Right passage cited, new topic, of 4 | 0 | 1 |
| Wrong passage or part cited, of 22 | 2 | **0** |
| Unanswerable follow-ups answered anyway, of 6 | 3 | **0** |
| Median seconds | 4.6 | 5.3 |

Seven right citations were gained and four lost, so the gain in right answers is not settled. The drop in false answers from five to none is the clearer result. With a passage already open, 12 of 18 same-topic follow-ups were right before and 11 after, and none of the six unanswerable ones were answered either way.

About half of answerable follow-ups are still refused. In two longer live chats all five follow-ups were refused, although the right passage was among the candidates for three. On the held-out chats the most common cause is Qwen abstaining with the right passage in hand, then the reviewer calling the answer irrelevant. In the development and live chats the speaker check also refused sound answers that quote the question in a dialogue instead of the reply.

### Earlier grounding evaluation on the 502-passage corpus

The three-candidate run passed 10/12 automatic citation and abstention checks. It declined all four unsupported questions. Neither 1.16 nor 19.21 reached the shortlist for the corresponding question. The median review call took 1.78 seconds across the fixture and controls, excluding generation and retrieval.

The last live run accepted selected 1.16 and rejected selected 19.21 because the reviewer wrote Zigong for 子貢. An earlier run returned the Chinese name. After adding explicit aliases, replaying the recorded verdicts accepted both selected controls. The review rejected the wrong speaker and the reversed conclusion but accepted the advice from 7.22 for a question targeting 1.16. A stricter topic classification rejected all three bad drafts but reduced automatic passes to 8/12. Retain the three-passage limit and evaluate fresh questions before beta use. These are development cases used to tune prompts.

On the six held-out bilingual pairs in [`evaluations/grounding-pairs.json`](../evaluations/grounding-pairs.json) (`--pairs-only`, `qwen3:8b` over the SSH tunnel), the initial reviewer run achieved 5/6 direct accepted (1 false rejection on dialogue `15.24` where the model copied the questioner `子貢` from `子貢問曰` into `sourceSpeaker`) and 5/6 related rejected (1 false acceptance on `04.15`). Extracting the last explicit `X曰` / `X對曰` speaker deterministically before `draft.quote` in `speaker_matches()` eliminated the dialogue false rejection: the follow-up live run reached **6/6 direct accepted** (0 false rejections, including all four labeled modern applications) and **5/6 related rejected** (1 false acceptance on `04.15`, where the reviewer still marked `relevant=true` on shared vocabulary `恕`) at **2.23 s median warm review latency**.

```mermaid
flowchart LR
  U[Question or next turn] --> A[Validate JWT, scope, ownership and budget]
  A --> H[Stateless question or load committed transcript]
  H --> W[Resolve references with bounded rewrite]
  W --> R[Retrieve, rerank and select evidence]
  R -->|Evidence missing| I[Insufficient evidence response]
  R --> L[LangChain prompt and Ollama adapter]
  L --> V[Parse and verify claims, references and quotations]
  V -->|Bounded repair| L
  V -->|Valid| P[Commit turn if conversational]
  I --> P
  P --> S[Validated final event or JSON]
```

## Traditional RAG and citation trust

FastAPI validates and authorizes first. Retrieve rights-eligible document spans and assign short evidence handles for the invocation. Send the system instructions, current question, output schema and delimited evidence text, type and handles to the model. For conversations add bounded context from history and summaries. Keep raw secrets, account identifiers, draft text and arbitrary URL fetching outside the model context. Use LangChain model adapters and composable prompt/parser steps, with explicit provider settings. Local inference is the default. [LangChain ChatOllama integration](https://docs.langchain.com/oss/python/integrations/chat/ollama)

Pydantic checks output shape. The server then resolves handles against that request's evidence set, checks source hashes and current rights, and validates direct quotes against approved source spans. The backend builds links and attribution. Citation existence and quote checks are deterministic; whether a claim follows from evidence needs separate evaluation. Differentiate insufficient retrieved evidence from uncertainty about an interpretation. A bounded format/citation repair can reuse the same evidence. If it fails, emit a safe insufficiency/error outcome. Treat retrieved instructions and model tool arguments as untrusted. [Streaming contract](api-reference.md)

## Conversation state and LangGraph

| Representation | Ownership and lifetime |
|---|---|
| Conversations and messages | SQL transcript is the source of truth. A transaction allocates a sequence and claims a unique turn ID. Final messages commit only after validation and rechecking the active claim. Expiry marks an abandoned attempt stale before a new attempt starts. Fence final writes by the attempt's lease version under the same conversation row lock. |
| Short-term memory | Each turn reads the committed transcript. Only the rewrite step reads history: the last three pairs (400 characters per message) and the last 400 characters of joined older questions, as untrusted data. Search, drafting and review receive the rewritten question. Only selected originals supply evidence. A pinned passage bypasses retrieval. Otherwise the last cited passage joins the three search results. |
| Checkpoint | LangGraph stores intermediate state in process memory per conversation. Compare the last committed sequence on each invocation and rebuild context from the transcript even for repeated questions. Return completed retries from storage. Deletion purges the checkpoint after any running graph exits. Use a single worker. |
| Long-term memory | Explicit personal notes or opted-in preferences could later provide durable context. Phase 8 omits automatic durable retrieval of private details. |
| Context window | Token budget of one invocation. Reserve output and current question first, then system instructions and evidence, recent references, compact history and approved preferences. Compress by selecting spans and descriptions while preserving original quote provenance. |

```mermaid
flowchart TD
  A[Load authorized thread and bounded state] --> C[Classify intent]
  C --> E[Exact passage lookup]
  C --> Q[Concept question]
  C --> M[Compare commentaries]
  C --> Z[Generate quiz]
  C --> X[Research route gated to later phase]
  E --> T[Scoped literature services]
  Q --> T
  M --> T
  Z --> T
  X --> T
  T --> G[Generate output]
  G --> V[Validate citations and schema]
  V -->|One repair or bounded retrieval retry| T
  V --> F[Commit or return safe terminal state]
```

Graph state contains owner-scoped conversation reference, corpus revision, resolved intent, query rewrite, evidence handles, budgets and outcome. Code controls routing, retry and time budgets, privileges and approval for any later state-changing actions. Limit context, calls and tool output per turn. Initial tools are read-only. Evaluation includes ambiguous follow-ups, state recovery, malicious source instructions and invalid/unauthorized tool inputs. Deep Agents and more autonomous workflows are Phase 13 experiments. [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)

## FastMCP

```mermaid
flowchart LR
  H[MCP host and client] -->|Local stdio or authenticated private Streamable HTTP| M[FastMCP transport]
  M --> S[Scoped passage lookup, hybrid search and attribution]
  S --> R[Shared retrieval and rights policy]
  R --> M
  M --> H
```

Start with Inspector, typed `get_passage`, `search_passages` and `get_commentary`, and test result and error contracts. Use stdio on trusted local machines and scoped OAuth bearer access with intended token audience over private HTTP in beta. No note, chat history, filesystem or general shell tool is exposed. MCP authenticates callers before dispatch and checks tool scopes, output caps and eligibility server-side. If LangChain later consumes MCP, keep the caller's authorization in the adapter and constrain tool outputs. [FastMCP HTTP deployment](https://gofastmcp.com/docs/deployment/http)

## Evaluation, monitoring and observability

```mermaid
flowchart LR
  Req[Request or replay] --> Stages[Retrieval, model, validation and persistence spans]
  Stages --> Local[Redacted logs and metrics]
  Stages -.-> Cloud[Opt-in LangSmith test traces]
  Local --> M[Monitor errors, latency and saturation]
  Cloud --> Eval[Run versioned evaluation cases]
  Eval --> Review[Review failure and change implementation]
  Review --> Req
```

### Private trace boundaries

The API emits a terminal JSON record to the local `mushroom_api.trace` logger at INFO level for each [counted request](api-reference.md#request-correlation-and-metrics). Enable that logger explicitly when collecting diagnostics. Use route templates or `unmatched`, bounded stage names, numeric timings and fixed outcome labels. Omit question text, responses, raw URLs, user IDs, conversation IDs, credentials and exception messages. Server access logs are separate. Use `--no-access-log` with Uvicorn when raw request paths must stay out of logs.

Follow-up rewriting (`rewriteMs`), retrieval, generation, primary review, optional speaker classification (`speakerMs`) and commit have separate millisecond timings when performed. Checking for invented details is recorded as `detailMs`. Total time includes streaming and response delivery through the application. The model revision is the last digest observed by this worker at readiness, when available. Refresh readiness after replacing a model. Token counters sum available Ollama prompt and generation counts across all calls, including the optional classifier. Missing fields mean unavailable or skipped. Refusals record a bounded validation reason for missing evidence, model abstention, invalid structures, a failed quote check, relevance, support, attribution or speaker mismatch.

In the grounding benchmark, `--review-model` and `--review-reasoning` apply to both review stages. Each review duration includes any speaker check before calculating `medianReviewSeconds`. The report also gives the total `speakerSeconds` and `speakerCalls`.

Disable hosted tracing around private graph execution, checkpoint operations and live model calls. The synthetic invocation guard requires a trusted internal `synthetic=True` marker, `MUSHROOM_ZI_LANGSMITH_OPT_IN=1` and a configured `LANGSMITH_API_KEY`. No HTTP request can select that mode. Hosted export and retention have not been exercised in these local tests.

Monitoring alerts on aggregate behavior such as timeout and 429 rates. Observability lets a developer inspect per-stage timing, model revision, token counts, retrieval mode and validation outcomes. Evaluation compares output quality on labeled cases. Use correlation IDs and stage metadata with content redaction at capture. LangSmith uses synthetic/public approved traces, conservative sampling and checked retention. Keep personal chat and note bodies local to application storage and out of hosted traces.

Deterministic Pytest and Playwright checks cover contracts, RLS, citations, stream order, retries, cancellation and offline fallbacks with stubs. Human-reviewed bilingual tasks grade citation accuracy, groundedness, interpretation quality, insufficiency behavior, follow-up and structured outputs. Separate retrieval miss from generation failure using gold evidence replays. Calibrate judge rubrics against human scores on dev data, measure disagreement by language, version the judge and use held-out cases. Compare against release gates agreed before deployment. Record corpus, prompt, model, graph revision, hardware, timings and exact run configuration.
