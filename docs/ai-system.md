# AI workflows, validation and observability

**Status:** Proposed. Introduce deterministic two-step RAG before multi-turn graphs or tools. Keep the [API contract](api-reference.md) and [retrieval eligibility rules](retrieval.md) shared across entry points.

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
| Short-term memory | Recent committed turns, active passage and bounded summary. Rebuild using transcript sequence and summary revision after stale/missing checkpoint. |
| Checkpoint | Restricted LangGraph thread per app conversation, supporting resume around nodes. Store IDs and minimal state. Stage checkpoint writes with turn identity. On restart, reconcile against committed sequence, discard obsolete branches or rebuild state. A retry that observes a final SQL row returns that row. |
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

Monitoring alerts on aggregate behavior such as timeout and 429 rates. Observability lets a developer inspect per-stage timing, model revision, token counts, retrieval mode and validation outcomes. Evaluation compares output quality on labeled cases. Use correlation IDs and stage metadata with content redaction at capture. LangSmith uses synthetic/public approved traces, conservative sampling and checked retention. Keep personal chat and note bodies local to application storage and out of hosted traces.

Deterministic Pytest and Playwright checks cover contracts, RLS, citations, stream order, retries, cancellation and offline fallbacks with stubs. Human-reviewed bilingual tasks grade citation accuracy, groundedness, interpretation quality, insufficiency behavior, follow-up and structured outputs. Separate retrieval miss from generation failure using gold evidence replays. Calibrate judge rubrics against human scores on dev data, measure disagreement by language, version the judge and use held-out cases. Compare against release gates agreed before deployment. Record corpus, prompt, model, graph revision, hardware, timings and exact run configuration.
