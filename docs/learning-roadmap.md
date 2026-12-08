# Learning roadmap

**Status:** Phase 0 architecture available for review. Baseline measurements are recorded in [retrieval](retrieval.md#historical-baseline). Learning progress advances when the user can explain or reproduce the checkpoint. Later topics remain planned.

Phase 1 compatibility exercise is available in `scripts/test_validate_corpus.py`. Trace raw JSON to `BookRecord`, compare the round-trip to the input, and explain why cross-book duplicates are checked after a single book validates.

For the extraction exercise, run `python scripts/parse_legge.py` and find Book I, English label `II`. Trace the two recorded line ranges to the raw file. Explain why changing the Chinese chapter while the English paragraph is still open requires one buffer per language. [Extraction walkthrough](corpus-source-migration.md#read-only-extraction)

For the alignment exercise, compare 14.26 and 14.28 in the [report](legge-alignment-review.md#book-14). Trace their proposed raw line ranges and explain why a normalized exact match can still require review when one canonical passage spans two printed chapters.

For the staging exercise, compare `analects.15.01` and `analects.15.02` in `artifacts/legge-stage-all-books/book-15.json`. The first ends with a reply about military affairs and the second begins with the departure. Follow the manifest offsets for the shared raw line and explain how non-overlapping character selections can cite the same raw line. Re-run staging against the same output to verify repeatability. [Staging walkthrough](corpus-source-migration.md#reviewed-staging-batch)

For the reader exercise, search for `the way of the superior man is threefold` on the homepage and open 14.28 in English. Follow its source credit back to Book XIV, Chapter XXX in the Legge snapshot. Switch to Chinese and check that the passage ID stays the same. Compare the credit with 14.37 to see how the site handles a retained translation from a different edition.

| Phase | Learn and demonstrate |
|---|---|
| 0 | Trace one passage from JSON to static HTML, browser search, projected SQL evidence and verified RAG citation. Explain the distinction between stable ID, source locator and hash. |
| 1 | Decode Legge's UTF-8 snapshot, trace Roman headers and interleaved continuations, and compare source numbering with stable passage IDs. Validate a candidate with Pydantic, explain why normalized comparison data is derived, then predict the result of duplicate-ID and ambiguous-alignment fixtures. Re-run unchanged inputs to demonstrate idempotence before tracing static generation and TypeScript contracts. [Migration exercises](corpus-source-migration.md#implementation-chunks-after-review) |
| 2 | Keys/cardinality, transactions, idempotency, Supabase JWT/RLS and auth versus ownership. Trace a retry and test an update as a second user. |
| 3 | Tokenization, TF-IDF, sparse vectors, inverted indexes, BM25 saturation and length normalization. Work a tiny corpus by hand and compare fixture rankings. |
| 4 | Transformer token IDs, batching, PyTorch inference, embeddings and cosine. Compare exact ranks from a hand-computed dot product and a SQL query. |
| 5 | RRF, bi- vs cross-encoder trade-offs, candidate budgets, precision/recall/MRR/nDCG. Change one retrieval parameter and measure held-out impact. |
| 6 | Ollama inference, quantization, prefill, decoding, KV cache, context, GPU offload, TTFT and concurrency. Run one controlled quantization or context-length experiment and explain the graphs. |
| 7 | FastAPI/OpenAPI, LangChain messages and Runnables, structured output, RAG, streaming and citation validation. Trace a requested quotation to a verified span and force an invalid citation case. |
| 8 | Conversation history, short/long-term memory, summaries, checkpoints and context windows. Replay an ambiguous follow-up and recover from a stale checkpoint. |
| 9 | Tracing vs monitoring vs evaluation, human labels and judge calibration, groundedness, latency and privacy. Compare model output under actual and gold evidence. |
| 10 | LangGraph state machines, conditional routing, middleware, authorization, bounded tool calls and human approval. Follow one quiz or comparison through typed state transitions. |
| 11 | MCP hosts, clients, servers, tools, resources and transports. Inspect an authorized tool call and an out-of-scope rejection. |
| 12 | Containers, volumes, networking, HTTPS, preview vs production, CI/CD and graceful degradation. Shut down an isolated runtime and verify static reader availability and recovery. |
| 13 | Explore Deep Agents, batching, alternate inference runtimes and fine-tuning only against a measured need. Explain the observed benefit, cost and regression risks. |

Each coding checkpoint starts with objective, data flow, concept, trade-offs and a small implementation plan. Finish by tracing one real input through changed code, running checks, explaining failures and recording the remaining work. [Implementation milestones](implementation-roadmap.md)
