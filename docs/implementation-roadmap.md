# Implementation roadmap

Phase 0 architecture is documented. The Phase 1 [Legge source migration](corpus-source-migration.md) is live. Provider setup and local inference experiments are in the [deployment guide](deployment.md).

| Phase and status | Dependencies and deliverable | Exit criteria and external gate |
|---|---|---|
| **0 · Audited and documented; review pending** | Current reader, corpus and search inspected. Target stack, structure, data, API, retrieval, AI and operations defined. | Verify baseline and docs, present decisions for review. |
| **1 · Foundation and source migration, public reader verified** | All 20 books passed review. The export and search fixture use Legge, with Muller's attributed 14.37 retained. Playwright checks the production export in CI. The public Vercel release passed the hosted reader checks. | Passage IDs and Chinese text are preserved. Expanded evaluation fixtures and keyboard and failure-path coverage remain open. |
| **2 · Supabase and Auth, planned** | 1 → SQL corpus and account migrations, versioned projection/checksums, narrow FastAPI surface as needed, bookmarks, notes and reading progress via Supabase. | Replay sync verifies idempotency, deletion and rollback. RLS tested with two users and anon. Isolated DB/auth redirects configured. |
| **3 · Lexical expansion, baseline tested** | 1 → preserve Python/browser parity, benchmark BM25 against TF-IDF using curated bilingual data and known misses. Can run locally while 2 environment is pending. | Both algorithms reproducible under the same corpus/filter settings. Print held-out ranking and cost differences. |
| **4 · Dense embeddings, planned** | 2 and 3 → install compatible PyTorch/Sentence Transformers, pin BGE-M3, derive vectors from eligible evidence and query pgvector exact cosine. | Model dimension, revision, ingest reuse and filtered exact result checks pass. Cross-language results measured and exact/HNSW compared if needed. |
| **5 · Hybrid retrieval, planned** | 3 and 4 → fuse independent evidence IDs, metadata-filter, evaluate multilingual reranking. | Ablations and held-out metrics recorded with latency and citation-group regression checks. |
| **6 · Local inference, planned** | Hardware review and compatible models; can run in parallel with 3–5 design when approved. Compare Qwen/Llama/Gemma and private reachability. | Record quality, loading, latency, throughput, memory and optional power. Verify PC loopback and Tailscale policies. |
| **7 · Traditional RAG, planned** | 5 and 6 → expand FastAPI and generated client, compose LangChain retrieval/prompt/model steps, validate citations and connect assistant. | Structured JSON/SSE behavior, groundedness, cancellation, insufficient evidence and offline fallback verified. |
| **8 · Conversational RAG, planned** | 2 and 7 → transcripts, owner scope, LangGraph checkpoints, bounded query rewriting and context compression. | Follow-ups, retry, deletion, thread isolation and state reconciliation verified. |
| **9 · Evaluation and safeguards, planned** | Builds on earlier security and tests. Add LangSmith opt-in, reviewed generation fixtures, calibrated judge and stage tracing. | Redacted traces and reproducible human/judge report, schema/citation and tool trust tests, latency baseline. Optional approved Gemini comparison. |
| **10 · Workflows, planned** | 8 and 9 → explicit LangGraph routes and state, typed tools, bounded retries, quizzes and commentary comparison. | Route, tool scopes and budget behavior tested with representative bilingual cases and dangerous input rejected. |
| **11 · FastMCP, planned** | 5 and validated shared services from 7/10 → local stdio then private authenticated MCP tools. | Inspector transcript and external client compatibility, scoped auth, bounded outputs and corpus eligibility verified. |
| **12 · Deployment hardening, planned** | Earlier previews and private prototypes → Docker/Compose, restart and health, CI releases, Vercel/Supabase/Tailscale configurations and rollback. | Permission policy, release artifact, failure isolation and recovery exercised. Confirm real costs and verified private network. |
| **13 · Advanced, deferred** | Core stable, benchmark evidence and explicit review → consider Deep Agents, research workflows, llama.cpp/vLLM, batching, optimization, multi-agent, human approval, LoRA and public AI. | Each experiment has a measured objective and decision. Public AI requires explicit cost/security and reliability approval. |

## Next implementation chunk

The public release checkpoint is complete. Phase 2 covers the SQL corpus projection and account features. The Phase 1 browser and retrieval coverage items remain open. [Deployment record](deployment.md#external-gates)
