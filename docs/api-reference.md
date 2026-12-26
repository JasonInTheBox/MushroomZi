# HTTP API, Pydantic and TypeScript contracts

**Status:** The private prototype implements health, readiness, conversations and answers with selected or automatically retrieved evidence. The broader contract is planned. Existing static passage URLs and browser keyword search continue to work independently.

## Private passage prototype

The installable [FastAPI package](../apps/api/) runs from the repository root on the inference host. Use Python 3.12 and an existing local Ollama server with `qwen3:8b` installed, cloud features disabled and the model port bound to loopback. Install the package in the isolated API environment. Reinstall after edits.

```powershell
uv venv .venv/api --python 3.12  # first setup only
uv pip install --python .venv/api/Scripts/python.exe -r requirements.txt ./apps/api
.venv/api/Scripts/python.exe -m pytest apps/api -q
```

Set `MUSHROOM_ZI_API_TOKEN` to the same randomly generated secret on the operator client and API host using private environment settings. Use at least 32 non-whitespace ASCII characters. Keep this operator secret out of Git, browser code and logs. Run a single worker on the host.

```powershell
.venv/api/Scripts/python.exe -m uvicorn mushroom_api:create_app --factory --host 127.0.0.1 --port 18000
```

On the client forward only the API with `ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:28000:127.0.0.1:18000 inference-host`, replacing the alias with your configured host. In a separate client terminal with the operator secret set, run the following.

```powershell
$url = 'http://127.0.0.1:28000'
$headers = @{ Authorization = "Bearer $env:MUSHROOM_ZI_API_TOKEN" }
Invoke-RestMethod "$url/healthz"
Invoke-RestMethod "$url/readyz" -Headers $headers
$body = @{ question = 'What should I focus on when misunderstood?'; locale = 'en'; activePassageId = 'analects.01.16' } | ConvertTo-Json
Invoke-RestMethod "$url/v1/answers" -Headers $headers -Method Post -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
```

Health is unauthenticated. Readiness checks whether Ollama lists the configured tag. Readiness and answers require either the operator token (`MUSHROOM_ZI_API_TOKEN`) or an allowlisted Supabase access JWT when `MUSHROOM_ZI_SUPABASE_ISSUER` is configured. JWT mode verifies `ES256`/`RS256` signatures against cached public JWKS (`MUSHROOM_ZI_SUPABASE_JWKS_URL`, defaulting to `{issuer}/.well-known/jwks.json`, with one refresh on key rotation), checks `iss`, `aud` (`MUSHROOM_ZI_SUPABASE_AUDIENCE`, default `authenticated`), `exp`, and `sub`, and requires `sub` to appear in `MUSHROOM_ZI_BETA_USERS` (returning 401 for invalid tokens, 403 for authenticated non-beta callers, and 503 if JWKS cannot be loaded). Questions require 1–500 trimmed characters and `en` or `zh`. An explicit `activePassageId` bypasses retrieval and returns 404 if missing from the corpus. Omitting it or sending null requires the retrieval worker below. The lightweight worker returns 503 in that case. One request runs per worker. Overlap returns 429 and model unavailability returns 503.

The server hashes the original Chinese projection for `corpusRevision`. Qwen receives candidate IDs and their Chinese originals alongside the question. With the approved notes on it also receives [Legge's translation](retrieval.md#drafting-with-legges-translation) of each candidate to read, never to quote. The server requires an ID from that set, a nonempty explanation and a quote containing at least two Han characters from that specific original. A [slightly miscopied quote](ai-system.md#refusals-with-the-right-passage-in-hand) is replaced by the source wording, and anything further off is refused. Sending `Accept: text/event-stream` streams typed `progress` (`retrieving`, `generating`, `reviewing`), `final` (`Answer`), or `error` (`model_unavailable`) SSE frames over the same route and releases the worker slot on disconnect or error. Run `python scripts/export_api_schemas.py` to regenerate [`apps/api/schemas/v1-answer-stream.schema.json`](../apps/api/schemas/v1-answer-stream.schema.json) and [`web/src/lib/answer-api.generated.ts`](../web/src/lib/answer-api.generated.ts), or pass `--check` to verify no drift. For local split-port browser development, set `MUSHROOM_ZI_CORS_ORIGINS` (for example `http://127.0.0.1:3000`; omitted denies CORS by default) on the API and `NEXT_PUBLIC_ANSWER_API_URL` in `web/.env.local` alongside the Supabase public variables to show the private `Ask Mushroom Zi` panel on passage pages.

Only drafts passing these checks go to a second Qwen call with the question, cited original, Legge's translation, quote and explanation. The API requires a direct topic match and explicit approval of claim support and attribution. If the reviewer extracts a speaker from the answer, the name must agree with its source label and appear before 曰 in the original. The comparison recognizes 子 and 孔子 for the Master and a limited set of English aliases for Confucius and Zigong. It can miss implicit speakers or reject unusual phrasing. When this name check is the only failure, a third short call decides whether the answer merely describes that person. Anything other than a clear yes withholds the answer. An answer that passes is then compared with the Chinese and Legge's translation for [invented details](ai-system.md#invented-detail-experiment). This usually adds about half a second, and sometimes over 20 seconds. The worker stays busy during all calls. A failed check, malformed output or empty evidence returns `insufficient_evidence` with a localized notice and no citations. Model transport failures return 503. The server builds citation links, metadata and hashes from the corpus. The JSON response shape is unchanged. The same model can repeat its own errors.

### Optional retrieval worker

Prepare the [CPU environment and pinned snapshot](retrieval.md#phase-4-local-semantic-benchmark) on the operator machine. Start the [private Ollama tunnel](deployment.md#private-cli-session), set the operator token locally and run from the repository root. Omit the port override for local Ollama. Keep the model tunnel private because it bypasses API authentication.

```powershell
uv pip install --python .venv/semantic/Scripts/python.exe -e ./apps/api
$env:MUSHROOM_ZI_OLLAMA_PORT = '21434'
.venv/semantic/Scripts/python.exe -m uvicorn retrieval_api:create_app --app-dir scripts --factory --host 127.0.0.1 --port 18000
```

In another terminal with the same token, try a question without a selected passage.

```powershell
$headers = @{ Authorization = "Bearer $env:MUSHROOM_ZI_API_TOKEN" }
$body = @{ question = 'Must harmony mean agreement? Explain the contrast and give one modern example of disagreeing with a colleague.'; locale = 'en' } | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:18000/v1/answers -Method Post -Headers $headers -ContentType application/json -Body $body
```

Startup verifies the model weights and loads or builds the SQLite vector cache. BM25 and BGE-M3 rank publishable records. Reciprocal rank fusion combines the top 30 from each and groups them into up to three distinct passages. The approved notes in `content/annotations/analects-pilot.json` are on by default. Set `MUSHROOM_ZI_ANNOTATIONS_PATH` to another file to replace them, or to `off` to turn them off. A missing file stops startup. With notes on, startup also indexes editorially `approved` bilingual `teaching` records into the joint retrieval pool and enables approved-turn speaker verification in `apps/api` (ignoring `draft` and `needs_revision` entries). Only authoritative passage IDs cross into answer generation. Restart after corpus or annotation changes.

## Request correlation and metrics

The private API echoes a trimmed `X-Request-Id` of 1–64 ASCII letters, digits, periods, underscores or hyphens. Missing or invalid IDs receive a UUID. Use an opaque identifier free of personal or credential data, since accepted IDs appear in logs. Allowed browser origins can supply and read the header. Handled JSON errors and terminal SSE errors carry the same value in `requestId`. Preflight responses are handled by CORS.

Authorized operators and allowlisted beta users can call `GET /metrics` with the usual bearer header. Counters cover one worker and reset on restart. The response contains aggregate integers only.

| Field | Count |
|---|---|
| `requestsTotal` | Traced requests. Includes answer and turn submissions, replays, cancellations and HTTP errors. Successful health checks, metrics reads and conversation management are excluded. |
| `answeredTotal`, `insufficientEvidenceTotal` | New final answers and refusals, including streamed results and committed turns. A replay counts as a request without adding another answer. |
| `busy429Total` | Requests rejected with HTTP 429. |
| `unavailable503Total` | HTTP 503 responses plus terminal SSE model failures after HTTP 200 headers were sent. |
| `authRejectedTotal` | HTTP 401 and 403 responses. |

For example, one committed answer followed by a retry of the same turn adds two requests and one answer. A failed stream retains its original HTTP status in the trace and records `model_unavailable` as the outcome. See [trace boundaries](ai-system.md#private-trace-boundaries).

## Private conversations

Run one API worker. Use the signed-in beta configuration above for the reader. Apply `db/migrations/0005_conversations.sql` to the private Supabase database and set server-only `MUSHROOM_ZI_DATABASE_URL` for persistence. After upgrading an API that only hid deleted conversations, apply `0006_purge_deleted_conversations.sql` once to remove their stored text. Persistent conversations require an allowlisted account UUID. The operator token receives 403 on those routes. Without a database URL the transcript lives only in the API process.

| Route under `/v1/conversations` | Current JSON behavior |
|---|---|
| POST / GET on the collection | Create a thread (201) or list the caller's threads (default 20, limit 1–50). |
| GET / DELETE `/{id}` | Return the transcript or permanently delete the caller’s thread and its turns (204). Other owners and requests for missing or deleted threads receive 404. |
| POST `/{id}/turns` | Submit `ChatRequest` with a UUID `turnId`. Return a verified `TurnResponse` or the prior result for an identical retry. Conflicting claims return 409 and a busy model returns 429. |
| GET `/{id}/turns/{turnId}` | Recover the completed response. A missing result returns 404. |

Retry checks for a saved response before resubmitting the same ID on 404. The pending ID lasts while the question stays in the open panel. After reload use **Recent threads** for committed messages. Further questions use the currently open passage. **New thread** leaves saved conversations intact. **Delete thread** requires confirmation.

## Planned beta contract

| Operation | Input and response | Authorization and behavior |
|---|---|---|
| `GET /healthz`, `GET /readyz` | Minimal status and optional capability enum | Internal/private. Liveness checks process only, readiness checks dependencies per feature. |
| `GET /v1/passages/{id}` | `PassageResponse` | Read published source data through the allowed deployment boundary. Missing/retired ID returns 404 or a stable tombstone if routing requires it. |
| `POST /v1/search` | `SearchRequest → SearchResponse` | Runtime search is private initially. The browser continues local lexical search. Use POST to keep query text out of URL logs. |
| `POST /v1/answers` | `QuestionRequest → ChatResponse` or SSE | Stateless, authorized beta. Select SSE with `Accept: text/event-stream`. |
| `POST /v1/conversations` | `CreateConversationRequest → Conversation` | Owner assigned from JWT; app creates UUID. |
| `GET /v1/conversations[/{id}]` | Cursor list or detail with paginated messages | Owner only; stable time/ID cursor, bounded page size. |
| `POST /v1/conversations/{id}/turns` | `ChatRequest → ChatResponse` or SSE | Owner only; unique turn ID, serialized order. Retry returns persisted result for identical payload or 409 on mismatch/in-progress. |
| `GET /v1/conversations/{id}/turns/{turnId}`, `DELETE /v1/conversations/{id}` | Read status/result or delete permanently | Owner only. Deletion removes the conversation and its messages from the database, then purges the in-memory graph state. |
| Account CRUD | Supabase Auth plus typed RLS-protected profiles, bookmarks, progress and notes | Browser uses caller token. Server routes introduced only where an application-specific workflow needs them. |

## Field contracts

- **Corpus and ingestion:** Pydantic `Work`, `Book`, `Chapter`, `Passage`, `Original`, `Variant`, `Translation`, `Commentary`, `Source`, `Rights` and `SourceRef` mirror the [editorial schema](data-model.md). `IngestionManifest {schemaVersion,corpusRevision,inputChecksum,pipelineVersion}` and `IngestionReport {releaseId,added,updated,retired,reusedEmbeddings,errors[]}` are internal CLI artifacts.
- **Passages:** `PassageResponse {id,chapterId,number,original,translations[],commentary[],themes[],corpusRevision}` shares a read projection with the runtime retrieval corpus. Public output applies rights classification, retains editorial labels and emits only approved generated project commentary where intended.
- **Search:** `SearchRequest {query,language?,mode?,filters?,limit?}`. Initial bounds 1–500 trimmed Unicode characters and 1–20 results. Language/mode/kind are enums; filters accept bounded lists of books, languages, themes and evidence kinds. `RetrievedDocument {documentId,passageId,kind,language,text,score,revision,hash,sourceId,locator}` is internal. `SearchResponse {results[],corpusRevision,modeUsed,degraded}`, results `{passageId,rank,evidence[]}` with snippet and citation. A citation includes `documentId,passageId,contentHash,corpusRevision,kind,language,sourceId,sourceTitle,locator,attribution?,sourceUrl?,passagePath,quote?`. Citation paths and provenance are produced by the server.
- **Questions and state:** `QuestionRequest {question,locale,activePassageId?}` with bounded nonempty text and supported locale. `ChatRequest` adds a client UUID `turnId`. `Conversation {id,updatedAt}`, `Message {id,turnId,role,status,text?,citations[]}`. Internal `ConversationState` holds conversation ID, last committed sequence, summary version, active passage, rewrite, evidence IDs, node/budget status. Supabase stores the transcript; the state can be rebuilt or discarded without duplicating messages.
- **Answers:** `ChatResponse {turnId?,status,sections[],citations[],corpusRevision}` with `status=answered|insufficient_evidence`. Sections identify quote, interpretation, modern application or follow-up, with citation references. Only send `answered` when evidence passes server rules. For missing evidence return empty citations and an explicit message. Mark interpretations as generated and render strings as text.
- **Tools and evaluation:** Internal `PassageLookupInput {passageId,locale}`, `EvidenceSearchInput` uses the bounded search fields, `CommentaryLookupInput {passageId,language?,sourceId?,limit?}`; outputs are rights-projected passage/evidence objects. `EvaluationRecord {caseId,split,language,queryOrMessages,goldEvidence[],relevanceGrades,expectedBehavior,corpusRevision,configId}` carries human-reviewed labels. Store metric/run output separately.

```json
{"query":"What does learning through practice mean?","mode":"hybrid","filters":{"kinds":["original","translation"]},"limit":5}
```

Validate bearer claims before user operations. Return errors as `{code,message,requestId,details?}` with 401 invalid session, 403 scope/policy restriction, 404 unavailable or foreign resources, 409 turn conflict, 422 invalid input, 429 resource cap and 503 unavailable dependency. Redact internals and credentials. Explicit user-visible degradation metadata identifies fallback search modes.

## Streaming and client generation

Use authenticated `fetch` with JSON POST and SSE responses. Keep provisional events to `progress {stage}` or heartbeats, optionally negotiated with future preview semantics. A single `final {response:ChatResponse}` event follows validation and, for chat, transcript commit. An `error {code,requestId,retryable}` terminal event covers failures after headers. Disconnect cancels work where supported; if a final commit won the race, recover the response by turn ID. Discard progress on reload/retry. No citation or answer is final until the terminal typed response.

Expose the streaming union as a versioned JSON Schema alongside OpenAPI because OpenAPI client generation alone may produce only a stream transport type. Generate TS `PassageResponse`, `SearchRequest/Response`, `Citation`, `ChatRequest/Response`, `Conversation` and `Message` from HTTP schemas and generate or validate the SSE event union from the same server model source. Keep local browser-index types tied to the local export contract. Test examples, nullable/optional fields, error statuses and stream recovery against compiled client types. [FastAPI OpenAPI client generation](https://fastapi.tiangolo.com/advanced/generate-clients/)
