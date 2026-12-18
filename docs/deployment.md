# Deployment, security and development setup

**Status:** The public static reader passed verification on Vercel. Private connectivity and application account setup are pending their milestones. [Live reader](https://mushroom-zi.vercel.app)

| Environment | Components and path | Degradation |
|---|---|---|
| A · Local | Next.js via npm, Python venv, later FastAPI and an isolated local Supabase stack or separate development project. Use separate local Ollama and synthetic test data. | Core reader available even with backend stopped. Use mocked model and deterministic fixtures in regular CI. |
| B · Public literature | Vercel static assets, public reading and offline lexical mode, optional client-side Supabase Auth and RLS user features after Phase 2. Use the verified GitHub Actions export for the first deployment. The runner has Python, Node, and the reviewed corpus available. | Supabase outage pauses user features. No model call is needed for reading. |
| C · Private AI beta | PC serves beta Next.js export and FastAPI behind the same Tailscale Serve HTTPS origin. Use a loopback reverse proxy or a single FastAPI process for assets and API, with explicit path separation. Only authorized tailnet devices/users may reach it. Its auth redirects and database are isolated from the public site. | Vercel does not need tailnet access. PC offline disables private AI. Database downtime disables authenticated runtime features. |
| D · Public AI extension | Deferred. Separate approved architecture review for availability, managed capacity or cloud inference, ingress security, abuse protection, disclosures and spending. | Keep reading available and fail closed when AI budgets or authorization controls fail. |

For local commands and requirements see the [README](../README.md). Pick and pin a supported Python minor after checking the selected PyTorch and Windows/Linux wheel matrix. Keep local, test, preview and production credentials distinct. Use ignored env files plus documented example keys as the phases introduce runtime config; exclude secrets in root, API, model, Docker build context and CI artifacts. Typical public values: Supabase URL and publishable key. Server-only values: ingestion/least-privilege DB credentials, approved model/observability credentials and environment-specific JWKS issuer/audience settings. Protected deployment credentials live in GitHub/Vercel, outside client bundles.

## Authentication and access

```mermaid
sequenceDiagram
  participant U as Browser
  participant S as Supabase Auth
  participant F as FastAPI on private PC
  participant D as PostgreSQL
  U->>S: Sign-in and configured redirect
  S-->>U: Supabase session and access JWT
  U->>D: Supabase Data API with JWT for user CRUD
  D-->>U: RLS-filtered owned rows
  U->>F: Bearer JWT over HTTPS
  F->>S: Cache issuer's public JWKS and refresh on rotation
  F->>F: Verify claims and check beta membership and resource ownership
  F->>D: User-scoped token or least-privilege transaction with owner predicate
  D-->>F: Authorized data
```

Authentication establishes caller identity. Authorization decides ownership, role and scope for each operation. Use a supported Supabase signing-key setup. Verify algorithm, issuer, audience, expiry and subject using trusted keys. Handle missing/rotated keys without accepting unverifiable claims. The static browser keeps its scoped session through the Supabase client. Pin allowed auth redirect URLs, enforce HTTPS and CSP, and keep user/model text out of executable HTML. Use the caller JWT for naturally RLS-scoped operations. Dedicated backend writes enforce ownership transactionally when performed by a role outside the browser path. Server-side service credentials never travel to browsers or tool calls. CORS is denied by default; local split-port dev has explicit origins. [Supabase JWT reference](https://supabase.com/docs/guides/auth/jwts)

## Threats and operational controls

| Risk | Control and acceptance check |
|---|---|
| Private model exposure | Bind Ollama to loopback or a private Compose network with no published model port. Expose the UI/API only via Tailscale Serve, with an HTTPS tailnet policy and explicit app membership. From a permitted device verify HTTPS works and loopback inference remains inaccessible. From an excluded device verify the beta is unreachable. No Funnel or internet port forwarding. |
| Cross-user access | Owner assertions and RLS `USING`/`WITH CHECK`, parameterized SQL, separate reader/ingestion/checkpoint roles. Test with two authenticated users and anonymous requests against inserts/reads/updates/deletes, guessed UUIDs and cross-account conversation checkpoints. |
| Abuse and availability | Bound request bytes, tokens, model IDs, concurrent GPU jobs and per-user/IP usage. Use health/readiness, bounded timeout/retry policies, cancellation and restart behavior. Display reader UI independently when AI is offline. Test sleep, restart, outage, slow requests and full queue. |
| Untrusted evidence and tool output | Allowlist tools, scopes, evidence and model parameters; validate output and citations after generation. Build source links server-side, render text safely, allow vetted HTTP(S) URLs only and avoid raw provider exceptions. |
| Trace and account privacy | No raw private notes, messages, tokens or headers in remote tracing. Review retention and deleted-account cleanup, including checkpoints, logs and backups. Practice backup and restore of account data before depending on persistence. Free Supabase lacks included automatic backups and PITR. |
| Editorial release | Review source attribution/permission and schema before releasing HTML, indexes or ingestion. Exclude draft data from browser/CDN, external models and trace fixtures. Audit prior artifacts on revocation. |

Use Docker Compose to group API, local observability/test services if necessary, and the deployment profile. On Windows verify native Ollama/GPU before containerizing it, and bridge the host/container boundary with a restricted, tested connection if required. Keep PostgreSQL connections TLS-protected. In CI run unit, corpus, contract and browser checks on synthetic or reviewed fixtures, with local ephemeral DB/RLS tests as introduced. Model performance jobs run separately on the PC. Use explicit release workflows with rollback to a rights-eligible known-good static build and compatible DB revision.

## Cost and restrictions checked December 4, 2026

| Service | Planning allowance and gate |
|---|---|
| Vercel Hobby | $0 for personal/non-commercial use. 100 GB Fast Data Transfer and 1 million CDN requests listed. Validate actual limits before launch. Paid tiers are outside the current budget. [Hobby plan](https://vercel.com/docs/plans/hobby) |
| Supabase Free | $0, two active projects, 500 MB database, 50,000 monthly active users and pausing after one week of inactivity. Monitor database/egress, Auth rate limits and user-data backup requirements. Prefer local isolated dev to conserve hosted projects. [Supabase pricing](https://supabase.com/pricing) |
| Tailscale Personal | $0 for up to six users for personal use. Keep beta cohort within limits and verify eligibility. [Pricing](https://tailscale.com/pricing) · [Serve](https://tailscale.com/docs/features/tailscale-serve) |
| LangSmith Developer | One free seat and 5,000 base traces/month included, with pay-as-you-go beyond the allowance. Leave remote tracing off by default. Enable only after confirming hard limits or no paid billing, and cap total application trace count below the allowance. Check retention and extended trace costs. [LangSmith pricing](https://www.langchain.com/pricing) |
| Gemini API | Model-dependent free quota and paid usage. Google's unpaid terms describe possible product improvement use and human review; regional terms can differ. Use only explicitly approved public/synthetic benchmark data and keep billing disabled by default. [Pricing](https://aistudio.google.com/docs/pricing) · [Terms](https://aistudio.google.com/docs/terms) |
| PC and future hosting | No per-request Ollama fee. Storage, additional electricity and future GPU hosting can consume or exceed the budget. Measure and log incremental electricity before considering always-on operation. |

## External gates

**ACTION REQUIRED FROM ME** at the applicable milestones. Verify permissions in the relevant dashboard and share only nonsecret project identifiers, outcome, and redacted errors.

| When | Where and steps | Expected result and blocker |
|---|---|---|
| Before public preview | Verify the aligned Legge extraction and check preview assets for excluded raw or historical material. [Release scope](corpus-source-migration.md#release-scope) | Reviewed public corpus. Extraction and local tests can proceed independently. |
| Phase 1 · Verified | Stage the `mushroom-zi-static-site` artifact from a successful CI run with `--prod --skip-domain`, then promote the checked deployment. [Vercel staged deployment](https://vercel.com/docs/cli/deploying-from-cli#deploying-a-staged-production-build) | Verify HTTPS, `/search-index.json`, direct English and Chinese passage routes, search, prefetch requests, and public access without authentication. |
| Phase 2 | In Supabase dashboard, create separate free project(s) or approve local CLI/Docker dev, set Auth providers and exact redirects, configure signing keys, and apply reviewed migrations in development first. Verify two-user isolation and database readiness. | Environment reference and successful RLS tests. Gates hosted Auth. Keep credentials in the ignored environment or secret store. |
| Phases 6 and 12 | Follow [hardware and Ollama checks](#hardware-and-setup-gate). Install Tailscale on host and test device, sign in, approve HTTPS/Serve and explicit access policy, then test from permitted and excluded devices. If using containers, install Docker Desktop/WSL only if required and verify with `docker version` and `docker compose version`. Check sleep/restart behavior. | Private hostname and reachability results. Gates private beta and remote benchmarks. |
| Phase 9, optional | In LangSmith create a Developer project, review redaction/retention and add key to a local ignored env. Verify one synthetic test trace and its displayed fields. If approving Gemini, review project billing/quota and terms first, then run one synthetic benchmark. | Trace and experiment status. The local test suite can run without these. |
| Phase 12 | In GitHub configure deployment environment, scoped secrets and branch protection if appropriate. Verify required checks, a preview and rollback procedure before production. | Verified promotion steps. Gates automated releases. |

Download `mushroom-zi-static-site` from the successful run for the release commit. Extract `mushroom-zi-vercel.tgz` in an empty staging directory and link that directory to the Vercel project. The archive contains `.vercel/output/static` and `.vercel/output/config.json`. From the linked directory, `vercel deploy --prebuilt --prod --skip-domain --archive=tgz` stages those exact files. Verify the generated URL before using `vercel promote`. [Build Output API](https://vercel.com/docs/build-output-api) · [Vercel CLI](https://vercel.com/docs/cli/deploy)

On December 9, 2026, the Hobby project `junjie-liu/mushroom-zi` staged and promoted the checksum-verified Linux archive for `4832921`. Chromium verified the public domain without signing in. Search ranked 14.28 first for its Legge phrase, both language routes opened, and 14.37 credited Muller. The index served 1,073 records, the prefetch asset returned HTTP 200, and a missing passage and the raw source path returned HTTP 404. The generated deployment URL still redirects anonymous visitors to sign in. [CI artifact](https://github.com/JasonInTheBox/MushroomZi/actions/runs/47970222463) · [Vercel deployment](https://vercel.com/junjie-liu/mushroom-zi/3BirYAaSCneCJKg7z1gTfSwc6f1m)

## Local inference and benchmarking

**Status:** Verified native Windows GPU inference over SSH forwarding through Tailscale. The diagram describes the planned browser integration.

### First inference measurements

The Windows 11 host has a Core Ultra 9 185H, 16 GB RAM and RTX 4070 Laptop GPU with 8 GB VRAM and driver 621.24. Ollama 0.40.23 reported 100% GPU placement for [Qwen3 8B](https://ollama.com/library/qwen3:8b) (8.2B, Q4_K_M, Apache 2.0). The installed manifest matched the registry SHA-256 `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`. Ollama reported 5.59 GB of model allocation in VRAM. Cloud features were disabled. The tunneled version check succeeded and direct access to port 11434 from the client timed out.

The client measured time to first nonempty response text and completion over the forwarded streaming API. Decode speed uses Ollama's output token count divided by evaluation time. The settings below apply with one concurrent request, streaming enabled and five minutes of keep-alive.

| Run | First text | Completion | Tokens/s |
|---|---:|---:|---:|
| First launch, one request | 70.685 s | 87.216 s | 1.63 |
| Repeated prompt, median of three | 0.060 s | 0.555 s | 48.88 |
| Verified unload then reload, one request | 6.771 s | 7.353 s | 39.98 |
| Varied prompts after reload, median of three | 0.069 s | 0.629 s | 48.39 |

The first four requests used 學而時習之. The second set used 己所不欲，勿施於人, 溫故而知新, 三人行，必有我師焉 and 學而時習之 in order. Unloading leaves OS caches intact. These short prompts verify connectivity and generation only. One Chinese answer repeated the phrase with simplified characters. Bilingual quality, citation accuracy and sustained load remain untested.

### Private CLI session

The test host uses the [standalone Windows distribution](https://docs.ollama.com/windows) of Ollama 0.40.23 under `%LOCALAPPDATA%\Programs\MushroomZi-Ollama\v0.40.23`. The release archive SHA-256 is `c43626a8ce01eb4c7b87cc2feca472871ce4acf040c8a3ddccde176e02af8358`. For a host configured with that installation and an existing SSH alias, open a PowerShell terminal on the development machine and run the following command. Replace `inference-host` with the configured SSH alias.

```powershell
ssh -T -o ExitOnForwardFailure=yes -L 127.0.0.1:21434:127.0.0.1:11434 inference-host 'powershell.exe -NoProfile -Command "$env:OLLAMA_HOST=''127.0.0.1:11434''; $env:OLLAMA_NO_CLOUD=''1''; $env:OLLAMA_CONTEXT_LENGTH=''4096''; $env:OLLAMA_NUM_PARALLEL=''1''; & (Join-Path $env:LOCALAPPDATA ''Programs\MushroomZi-Ollama\v0.40.23\ollama.exe'') serve"'
```

Keep the session open. In a second PowerShell terminal on the development machine, verify the forwarded endpoint and run one request with the previously downloaded model.

```powershell
$url = 'http://127.0.0.1:21434/api'
Invoke-RestMethod "$url/version"
$body = @{
    model = 'qwen3:8b'
    prompt = 'Explain 學而時習之 in one short English sentence and one short sentence in modern Chinese. Do not add a citation.'
    stream = $false
    think = $false
    options = @{ temperature = 0; seed = 42; num_ctx = 4096; num_predict = 96 }
} | ConvertTo-Json
Invoke-RestMethod "$url/generate" -Method Post -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
Invoke-RestMethod "$url/ps"
```

Both listeners bind to loopback. The tunnel is for operator tests only. Any local process that can access the forwarded port can call the model while it is open. End the SSH session after testing and check the host listener before restarting. No startup task, public ingress or browser endpoint is configured.

```mermaid
sequenceDiagram
  participant B as Authorized browser
  participant T as Tailscale Serve
  participant F as FastAPI on PC
  participant O as Ollama
  participant G as CPU/GPU with local weights
  B->>T: HTTPS request and signed session
  T->>F: Same-origin reverse proxy
  F->>O: Bounded local inference request via model adapter
  O->>G: Load weights, prefill, decode with KV cache
  G-->>O: Tokens and timings
  O-->>F: Stream chunks and final metrics
  F-->>B: Progress and validated final response
```

### Hardware and setup gate

**ACTION REQUIRED FROM ME** when Phase 6 begins on the PC that will run Ollama, or authorize inspection if it is the connected workspace machine.

1. Open PowerShell. Run the following to identify CPU, RAM, OS, GPU/driver, disks and WSL state.
   ```powershell
   Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores
   Get-CimInstance Win32_ComputerSystem | Select-Object TotalPhysicalMemory
   Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version
   Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion
   Get-PSDrive -PSProvider FileSystem | Select-Object Name, Used, Free
   wsl --status
   ```
2. Read dedicated GPU memory in Task Manager → Performance → GPU. On NVIDIA, cross-check with `nvidia-smi`. Report CPU, RAM, GPU, dedicated VRAM, driver and free disk, with identifiers omitted. Verify acceleration and WSL needs for the chosen runtime against Ollama's official GPU/OS guidance. Lack of WSL alone does not block native Windows testing.
3. After reviewing compatibility and disk footprint, install Ollama from its official source if needed. Verify `ollama --version` and `Invoke-RestMethod http://localhost:11434/api/tags`. Pull approved model tags, verify digest and local execution with `ollama list` and `ollama ps`. Record observed offloading. This gates model benchmarks and private serving only. [Ollama documentation](https://docs.ollama.com/)

### Bilingual inference benchmark

Use the [private CLI session](#private-cli-session) with the three model tags already installed. Start with no model loaded and no concurrent users. For a local run on the inference host, add `--port 11434`. On the development machine, run these commands from the repository root with the project Python environment active.

```powershell
python scripts/benchmark_inference.py qwen3:8b > .venv/inference-qwen.json
python scripts/benchmark_inference.py llama3.1:8b > .venv/inference-llama.json
python scripts/benchmark_inference.py gemma2:9b-instruct-q4_K_M > .venv/inference-gemma.json
```

The [fixture](../evaluations/inference.json) pairs each question with two original excerpts loaded from the publishable corpus. Six questions are English and six Chinese. The model sees the text, passage numbers and choices. Expected answers and required clauses stay with the scorer. Four questions lack evidence for any option. This measures reasoning over supplied excerpts independently of retrieval.

Each run starts with a separate cold JSON request and times the same 12 questions in fixed order. The runner checks the loaded model digest against the installed tag and unloads the model afterward. Ollama streams JSON with temperature 0, seed 42, 4,096 context tokens, a 192-token output limit, five-minute keep-alive and Qwen thinking disabled. Reports include the fixture hash, model metadata, generated responses, time to first JSON text, completion time and decode speed. Token counts depend on the tokenizer.

A strict pass requires the four requested string fields, a nonempty explanation and the expected answer. For answerable cases the citation must match and the quote must be a verbatim substring containing the designated clause. For unknowns both evidence fields must be empty. Truncated outputs fail. The strict score can reject relevant alternative quotes and does not grade the explanation's language or accuracy. Review the generated text separately.

#### Comparison on the RTX 4070 Laptop GPU

One final run per model after all downloads finished, in Gemma, Qwen, Llama order. All used Q4_K_M on the host above. The fixture hash was `7f8c9ebd590ed6293f8bfeaf3b97b650fc75f6254f63b1eb2b25df7d7189bdd2`. All 36 responses had the required fields and finished within the output limit. All models unloaded between runs. No power measurements were taken.

| Model | Correct choices / 12 | Strict EN / 6 | Strict ZH / 6 | Abstained correctly / 4 | Required quotes / 8 |
|---|---:|---:|---:|---:|---:|
| Qwen3 8B | 12 | 5 | 6 | 4 | 7 |
| Gemma 2 9B | 11 | 5 | 5 | 3 | 7 |
| Llama 3.1 8B | 7 | 2 | 3 | 1 | 5 |

| Model | Cold completion | Median first JSON text | Median completion | Median tokens/s | VRAM / allocation (GB) |
|---|---:|---:|---:|---:|---:|
| Qwen3 8B | 7.72 s | 101 ms | 1.42 s | 47.0 | 5.59 / 5.59 |
| Gemma 2 9B | 33.26 s | 360 ms | 3.00 s | 23.9 | 5.64 / 7.42 |
| Llama 3.1 8B | 6.61 s | 95 ms | 1.26 s | 50.1 | 5.28 / 5.28 |

Ollama reported only partial GPU placement for Gemma. The cold measurement is one request per model and can include OS caching effects. Qwen and Llama had earlier test runs. The other columns use warm queries or Ollama's loaded allocation, which excludes other GPU activity.

Qwen is the leading candidate for broader testing. It identified 13.3 correctly but quoted consequences instead of the designated action. Manual review found that four of six Chinese questions received Chinese explanations from Qwen, two from Llama and none from Gemma. Llama selected a specific book despite the absence of a title in the evidence. This small multiple-choice fixture cannot establish open-ended answer quality.

The Qwen digest appears above. Additional installed manifests were [Llama 3.1 8B](https://ollama.com/library/llama3.1:8b) (Llama 3.1 Community License, `46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e`) and [Gemma 2 9B](https://ollama.com/library/gemma2:9b-instruct-q4_K_M) (Gemma Terms of Use, `c20bec88025f3aefa420efd64dca0ee4abc8e36078d6b74b0f660cdcbd5d1982`).

### Open-ended evidence review

The [open-ended fixture](../evaluations/open-inference.json) uses 12 fresh questions and source passages disjoint from the multiple-choice fixture. Each language has four answerable cases and two with insufficient information. The model returns a free-text explanation, a supported/unknown decision, a citation and a quote. Expected labels and clauses stay with the scorer. Use the same private CLI session and generation settings as above.

```powershell
python scripts/benchmark_inference.py qwen3:8b --open-ended implicit > .venv/open-implicit.json
python scripts/benchmark_inference.py qwen3:8b --open-ended explicit > .venv/open-explicit.json
python scripts/benchmark_inference.py qwen3:8b --open-ended explicit --reverse-evidence > .venv/open-reversed.json
```

The first run asks for the question's language. The second names English or modern Chinese explicitly. The third also swaps the two excerpts. Each run uses the same Qwen3 digest and 4,096-token context. The strict score checks response structure, evidence availability, citation and required verbatim clause. Language was reviewed manually across the 36 generated explanations. No independent scholarly review has been conducted.

| Instruction | Requested language | Strict passes | Correct citation and quote on answerable cases | Correct abstentions | Median warm completion |
|---|---:|---:|---:|---:|---:|
| Inferred language | 12/12 | 10/12 | 6/8 | 4/4 | 1.70 s |
| Explicit language | 12/12 | 10/12 | 6/8 | 4/4 | 1.70 s |
| Explicit, reversed excerpts | 12/12 | 10/12 | 6/8 | 4/4 | 1.95 s |

Both original-order runs gave advice from 1.16 but quoted 4.24. Reversing the excerpts fixed that case and changed the self-examination citation from 4.17 to 15.21. All three runs labeled the wealth question unknown despite explaining the qualification in 7.16. The original-order explanations also rendered 子貢 as “Zigan” in 19.21, even though the automated checks passed. The 4.17 responses omitted the requested concrete example.

Use Qwen3 8B for the next private prototype. Check citation IDs, exact text and agreement between the evidence decision and response before display. Verbatim matching alone cannot establish that a passage supports the claim. Keep generated interpretations distinct from primary text. These results cover supplied evidence only. Retrieval and public deployment remain separate evaluations.

### Experiments

Pin hardware/OS/driver and Ollama version, exact model tag and digest, parameter count, quantization, license, device/offload, context budget, prompt corpus, sampling configuration, max output, keep-alive, seed where supported, concurrency and path. Compare Qwen, Llama and Gemma at similar size/quantization where practical, then DeepSeek or Mistral if compatible. Use public or synthetic tasks for an optional approved Gemini baseline. Start from one warm request and separate cold tests with verified model unloading. Control background load and isolate single changing variables, randomize model/test order where practical, and report sample counts. Avoid relying on p99 with too few trials.

| Axis | Measurements |
|---|---|
| Family, size and quantization | Output quality, disk size, CPU/GPU and peak RAM/VRAM, cold vs warm performance. |
| Context size, CPU vs GPU, offloading | Prefill time, resource headroom, TTFT, output token rate, runtime memory, truncation/failure. |
| Cold/warm, streaming/non-streaming | Model load duration, end-to-end TTFT and total latency across repeated trials. TTFT for non-streaming clients is observed at response delivery; engine prefill remains measurable separately. |
| Serial vs bounded concurrent | Sustained requests/tokens per second, p50/p95/p99 with sample counts, queuing time, resource saturation and errors. |
| Direct Ollama vs LangChain vs FastAPI vs private remote | Same prompts and configuration to isolate adapter and network overhead. Add redacted telemetry timestamps so caller TTFT and verified-final time are measured separately. |
| RAG vs closed-book, small vs large evidence contexts | Quality with/without evidence, context and latency cost. Benchmark encoders/rerankers on CPU/GPU separately and while model workloads share resources. |

Ollama exposes load, prefill (`prompt_eval_duration`), decoding (`eval_duration`) and token count fields. With nanosecond timings, decoding tokens/sec = `eval_count × 1e9 / eval_duration`. Model weights require roughly parameters × quantization bits / 8 bytes before format/runtime overhead. KV cache grows roughly as `tokens × layers × 2 × KV heads × head dimension × bytes per element` per sequence before allocation effects. Offload, caching and queue behavior alter observed usage. Log resource peak and average watts where telemetry safely supports it. Annual incremental electricity is `average watts / 1000 × annual additional hours × local $/kWh`, including any extra uptime. [Ollama timing response fields](https://docs.ollama.com/api/generate)

Keep versioned scripts, dataset and manifests under `scripts/` and `evaluations/`, raw JSON/CSV in ignored artifacts and compact tables/charts in reviewed reports. Compare interpretation of Classical Chinese, modern Chinese/English answers, cross-language reading, citation correctness, faithful evidence use, insufficiency, structured replies, tool calls and ambiguous follow-ups. Choose a model only after quality, latency, memory and cost are measured.
