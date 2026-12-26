# Mushroom Zi 2.0 architecture and decisions

**Status:** Target design. The [migration inspection](corpus-source-migration.md) records the current corpus and path status. See the [product specification](product-specification.md) for requirements and the [implementation roadmap](implementation-roadmap.md) for sequencing.

| Layer | Definitive stack |
|---|---|
| Web | Next.js App Router, React, TypeScript, Tailwind CSS, Vercel, Vitest and Playwright |
| Python | FastAPI, Pydantic and Pytest |
| Data and identity | Version-controlled JSON, Supabase PostgreSQL and Auth, RLS, SQL migrations and pgvector |
| Retrieval | TF-IDF, BM25, BAAI/bge-m3, Hugging Face, Sentence Transformers, PyTorch, NumPy and scikit-learn where appropriate, cosine similarity, SQL/application metadata filters, RRF, and BAAI/bge-reranker-v2-m3 as the first reranking candidate |
| AI | Ollama on the personal PC, LangChain, LangGraph, FastMCP, LangSmith and optional Gemini. Evaluate Qwen, Llama and Gemma first, then DeepSeek or Mistral where hardware permits. Deep Agents is an advanced-phase candidate. |
| Infrastructure | Docker, Docker Compose, GitHub Actions and Tailscale |

```mermaid
flowchart LR
  Git[Editorial JSON] --> Build[Next.js build and offline projection]
  Build --> Vercel[Vercel static reader]
  Vercel --> Public[Public browser: reader and lexical search]
  Public <-->|Auth and RLS CRUD| SB[Supabase Auth and PostgreSQL]
  Git --> Import[Operator-run validation and ingestion]
  Import --> SB
  Beta[Authorized tailnet browser] --> Serve[Tailscale Serve HTTPS]
  Serve --> PC[PC: beta UI and FastAPI]
  Beta <-->|Beta session| SB
  PC <-->|TLS: JWKS, SQL and user-scoped data| SB
  PC --> ML[PC: embedding and reranking]
  PC --> Ollama[PC: Ollama on loopback or private network]
  Client[Authorized MCP client] --> MCP[Private FastMCP]
  MCP -->|Read-only shared library services| PC
  PC -.->|Opt-in sanitized traces| LS[LangSmith]
  PC -.->|Explicit public-data experiment| Gemini[Gemini]
```

- **Next.js build:** Read validated corpus, generate the finite set of locale and passage paths, and publish rights-filtered HTML and search records for a specific corpus revision. Preserve /, /en/passage/{id}, /zh/passage/{id} and UTC selection.
- **Browser:** Hydrate the daily card, local search and catalog. Build TF-IDF on first use, with baseline queries staying on-device. Public account pages can be a static shell using Supabase Auth and RLS with a publishable key and the signed-in user token. Private UI calls FastAPI on the same origin and keeps stream progress in memory.
- **FastAPI:** Thin routes validate inputs and identity, call retrieval and assistant services, enforce deadlines and limits, and validate output. Coordinate DB and model I/O asynchronously. Bound CPU/GPU jobs with a shared executor or queue. MCP shares library logic and rights policy.
- **PostgreSQL:** Enforces keys, transactions and RLS, executes metadata/vector queries and stores user state. Static reading and basic search continue through DB or PC outages.
- **Personal PC:** Runs private FastAPI, Ollama, encoders, reranker, synchronization and benchmark jobs. Requests are synchronous or streamed from the client’s perspective. Ingestion and indexing run as operator jobs. Optional external services receive data only according to the approved data policy.

## Repository layout

| Location | Responsibility and migration |
|---|---|
| `web/` | Keep the existing frontend, add Vitest and Playwright there. Move to `apps/web/` only when useful. |
| `apps/api/` | Installable Python package, routes, schemas, corpus, retrieval, RAG, agents and Pytest. Introduce modules when their consumers exist. |
| `content/` | Editorial books in `books/analects/`, draft offline pilot annotations in `annotations/`, schema and source metadata. Raw Legge TXT lives separately in `raw/analects/`. [Corpus migration](corpus-source-migration.md) records the path and source provenance. |
| `supabase/` | Versioned migrations, synthetic seeds and RLS tests. |
| `scripts/` | Corpus tools, indexing, evaluation and maintenance entry points. |
| `evaluations/`, `artifacts/` | Reviewed fixtures and reproducible manifests/reports in Git; ignored derived indexes and raw benchmarks. |
| `mcp_server/`, `infrastructure/` | FastMCP transport and tests; Compose and deployment files when needed. |
| `docs/`, `.github/workflows/` | Product, architecture, contracts and roadmaps; deterministic CI and explicit release jobs. |

A later web move must update npm Python hooks, corpus loader, Node fixture lookup, generated-asset ignore, CI paths/cache, nested agent rule, Vercel root and docs. Verify URL set, rights-filtered asset and production export before and after. Keep the historical HTML mapping evidence available for the legacy importer.

Use snake_case Python and SQL identifiers, kebab-case frontend files and camelCase on existing JSON/web boundaries. UI uses generated HTTP types and feature clients. API routes and MCP handlers depend on services, which depend on retrieval and storage adapters. Corpus validation/projection stays reusable by CLI and ingestion. Domain models avoid framework and model SDK dependencies. CI publishes only static pages and the rights-filtered text index. Rebuild runtime indexes from pinned corpus/model inputs. Keep weights, caches, secrets and checkpoint dumps out of Git.

## Contracts and open decisions

- [Data model and ingestion](data-model.md) and [API and streaming](api-reference.md)
- [Retrieval and evaluation](retrieval.md) and [AI workflows](ai-system.md)
- [Local inference](deployment.md#local-inference-and-benchmarking) and [deployment and security](deployment.md)
- [Implementation milestones](implementation-roadmap.md)

## Verification by layer

| Lane | Checks and fixtures |
|---|---|
| Pull request CI | Validate publication eligibility and stable IDs, check migrations on a fresh isolated database when introduced, use Pytest for corpus/API and provider stubs, Vitest for ranking/UI state, and Playwright for static routes, accessibility flows and assistant fallback. Include generated OpenAPI/type drift checks and negative ownership cases. |
| Release verification | Compare deployed static routes and index to the approved artifact, verify restart/readiness and role isolation in the target environment, and exercise restore and offline behavior. |
| Separate experiment jobs | Pin model/corpus/fixture versions for retrieval and generation evaluation, run model/hardware benchmarks on the PC, and record the trade-offs and evidence at each review gate. |

Review Legge alignment and publication scope before a public preview. Confirm beta cohort, whether to share a hosted beta database, conversation retention, and model/quality release targets at their respective gates. Proposed defaults are a separate beta environment, same-origin tailnet UI, and streaming progress followed by a validated final response. [Next.js static export reference](https://nextjs.org/docs/app/guides/static-exports)

## Decisions and operating constraints

### Hard operating constraints

Annual operating cost stays **below $20**, preferably $0. No mandatory paid database, always-on paid server, uncapped usage-based billing or exposed API keys. Enforce server-side rate, usage, model and spending limits before public AI or paid provider use. Core reading, daily lessons and browser search stay available through AI and DB outages. Start on a free subdomain. Recheck plans, quotas and terms before deployment. [Dated provider review](deployment.md#cost-and-restrictions-checked-december-4-2026)

### A-001, A-007, A-008, A-011 · Corpus and evidence

**Status:** Version-controlled JSON and stable passage IDs retained. The local corpus uses 502 reviewed Legge translations. Repeated originals at 14.37 and 14.38 were split at Legge’s chapter boundary. Stable passage numbers can differ from edition order, so the reader follows the reviewed JSON array.

**Context and options:** JSON per book supports editorial diffs and reproducible imports. Markdown simplifies long notes and complicates record validation. DB-first editing offers concurrent edits and requires a new editorial history and review model.

**Decision and consequences:** JSON remains authoritative and PostgreSQL is a runtime projection. Acquire Legge from the immutable local Gutenberg #4094 TXT. Use CTP as an editorial reference, with neither a website fetch nor an external literature API in the application pipeline. Align using Chinese text and reviewed locators, preserving IDs and requiring explicit review for Chinese additions or corrections. Retain the older corpus and its source-order mapping as historical evidence, with separate rights review for any continued use of its material. Record attribution and release eligibility explicitly. Revisit source handling when additional editions or concurrent editing warrant it. [Migration plan](corpus-source-migration.md) · [Corpus contract](data-model.md)

### A-002, A-003, A-004, A-005 · Static reader and runtime services

**Status:** Static Next.js retained. The definitive 2.0 stack supersedes Django exploration, hosted database deferral and the Cloudflare Pages/GitHub Pages candidacy.

**Context and options:** Static-only delivery covers the original reader. A live API for all reads would improve freshness and require service availability for the core experience. Adding runtime services beside the static reader preserves availability and supports account and AI features.

**Decision and consequences:** Use Vercel, FastAPI and Supabase for distinct roles. Start public account functionality with the static shell, scoped browser access and RLS. Add the runtime incrementally. Keep current web/corpus paths until a move can be verified end to end. Revisions require a static build and coherent runtime sync. Revisit request-time Next.js for demonstrated server-session or freshness needs.

Build the first static release in GitHub Actions and use the verified artifact for the staged Vercel deployment. GitHub Actions supplies Python and the corpus files for prebuild validation. Vercel receives the static output and its routes. [Deployment steps](deployment.md#external-gates)

### A-009, A-010 · Daily selection and retrieval

**Status:** UTC daily selection and browser TF-IDF implemented. Evidence-level hybrid ranking proposed.

**Context and options:** Browser ranking is viable on the small corpus and keeps queries local. Runtime-only ranking creates an availability dependency. Separate optional BM25, dense retrieval and reranking support more complex queries at additional latency. Evaluate each stage against the lexical baseline.

**Decision and consequences:** Preserve current UTC behavior, source attribution and basic search. Evaluate each ranker independently. Fuse at document identity, then group by passage while preserving distinct citations. Start exact cosine at current scale. Revisit HNSW after measuring recall, storage and latency. [Retrieval](retrieval.md)

### A-006, A-012 · Model and workflow boundary

**Status:** Ollama, LangChain, LangGraph and Tailscale selected. Model, beta cohort and any public AI remain open.

**Context and options:** Direct public-Vercel browser calls to private FastAPI introduce cross-origin and private network constraints. Bridging a Vercel function to the tailnet requires dedicated networking. A same-origin beta site on the PC requires authorized tailnet access and reduces cross-origin complexity.

**Decision and consequences:** Use a private same-origin beta. LangGraph coordinates conversations. A follow-up is first [rewritten into a complete question](ai-system.md#follow-up-questions), because raw history led Qwen to answer the previous question again. LangChain calls generate and review each draft. When speaker attribution is the sole remaining mismatch, a third call checks whether the named person is merely described. This recovers sound answers without overriding failures of relevance or support. When the approved notes are on, the draft step also reads Legge's translation, because the [two together](retrieval.md#drafting-with-legges-translation) cited far more right passages. Without the notes, Legge added more wrong citations than right ones. Citations always quote the Chinese. Keep scoped read-only MCP for later evaluation. Local inference is the default. Gemini is an explicit optional experiment. PC availability controls AI availability. Revisit after measurements and review public access separately. [AI workflows](ai-system.md) · [Deployment](deployment.md)

### A-013 · Passage annotations and evidence

**Status** — Approved notes are on by default in the private retrieval worker. The public reader's search does not use them.

The source edition and the editorial interpretation have different revision cycles. Store draft annotations in a [separate JSON file](../content/annotations/analects-pilot.json) keyed by stable passage ID and the SHA-256 digest of the original UTF-8 text. Keep translations, generated search terms, scholarly readings and relevance judgments separate. A source edit invalidates the corresponding annotation until the offsets and wording are checked again.

Use the existing local search stack to measure annotation fields independently. Index draft fields only in the offline benchmark. Approved teaching notes and speaker turns are live since they [raised right citations](retrieval.md#drafting-with-legges-translation) from 47 to 75 of 160 together with Legge's translation in drafting. Most were approved in bulk without individual reading, so they only affect ranking and speaker checks and are never cited. Pass ranked IDs back to the existing source resolver. The API continues to validate quotations against published originals. This preserves the evidence boundary and avoids adding a graph database, external API or online build dependency. Revisit after [review and retrieval evaluation](retrieval.md#phase-9a-structured-passage-pilot).

The pre-2.0 decision history remains in Git at `758cc67:docs/architecture-decisions.md`. Completed milestone plans and specs are available in the same revision under docs/superpowers/. The corpus mapping review remains linked from the migration plan.
