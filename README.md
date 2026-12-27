# Mushroom Zi 蘑菇子

A bilingual *Analects* reader and applied AI engineering learning project. The public app includes static reading, a daily passage and browser search. [Open Mushroom Zi](https://mushroom-zi.vercel.app). A private assistant is in development and [not yet reliable enough](docs/ai-system.md#what-limits-accuracy) for other readers.

For project context, see the [source migration](docs/corpus-source-migration.md), [architecture and decisions](docs/architecture-decisions.md), and [implementation roadmap](docs/implementation-roadmap.md).

| Path | Contents |
|---|---|
| `content/books/analects/` | Working copy of the existing Analects corpus, one JSON file per book. Schemas remain in `content/schema/`. |
| `content/raw/analects/james-legge.txt` | Git-ignored Project Gutenberg #4094 snapshot used to replay the migration. |
| `content/annotations/` | Approved passage notes used by the private assistant's search |
| `apps/api/` | Private FastAPI assistant that answers with cited passages through local Ollama |
| `db/` | PostgreSQL migrations and access tests |
| `evaluations/` | Fixed question sets for search and answers |
| `scripts/` | Python corpus validator, reviewed HTML importer, local search, benchmarks, private retrieval server, and tests |
| `web/` | Next.js static site that renders the corpus |

## Setup

Requires Python 3.12+ and Node.js 20.9+.

```sh
python -m venv .venv
.venv\Scripts\Activate.ps1        # Windows PowerShell
# source .venv/bin/activate        # macOS / Linux
python -m pip install -r requirements.txt
cd web && npm ci
```

Keep the virtual environment active when running web commands. `npm run dev` generates local search data, and `npm run build` validates the corpus and generates production search data. If PowerShell resolves `python` to a Windows Store alias, activate the venv before invoking npm, or run root corpus commands via `./.venv/Scripts/python.exe`. Serve the production artifact from `web/out/` with a static file server.
The reader uses system font stacks, so the production build does not need to fetch fonts from the network.

## Commands

| Run from | Command | Does |
|---|---|---|
| root | `python scripts/validate_corpus.py` | Check version 1 JSON Schema, Pydantic records, attribution, and corpus-wide IDs |
| root | `python -m pytest scripts` | Run validator, importer, and local search tests |
| root | `python scripts/import_analects_html.py --source PATH_TO_ARCHIVED_HTML --report mapping-preview.md` | Rebuild the historical source-order report without writing corpus files |
| root | `python scripts/parse_legge.py --summary` | Inspect Legge book headings, source-unit counts and diagnostics. Omit `--summary` for text and raw line ranges. |
| root | `python scripts/align_legge.py` | Generate the read-only Legge alignment report. Use `--format json` for complete source-unit coverage and backlinks. |
| root | `python scripts/stage_legge.py --output artifacts/legge-stage-all-books` | Generate or verify the 20-book Legge preview and its review manifest. |
| root | `python scripts/search_analects.py --query "學而時習" --limit 5` | Search locally and show matching evidence with its citation |
| root | `python scripts/search_analects.py --evaluate` | Measure Hit@5 and mean reciprocal rank on the reviewed query set |
| root | `python scripts/benchmark_search.py --rounds 100` | Compare TF-IDF and BM25 on the publishable corpus and report held-out ranks and latency |
| root | [Local semantic benchmark](docs/retrieval.md#phase-4-local-semantic-benchmark) | Compare BGE-M3 and TF-IDF on the same bilingual queries and check local pgvector |
| root | [Local hybrid benchmark](docs/retrieval.md#phase-5-local-hybrid-benchmark) | Reuse document vectors and compare seven ranking strategies |
| root | [Bilingual inference benchmark](docs/deployment.md#bilingual-inference-benchmark) | Compare local models on supplied Analects evidence, abstention and response time |
| root | [Private passage API](docs/api-reference.md#private-passage-prototype) | Ask Qwen about one selected passage over loopback |
| root | [Private retrieval server](docs/api-reference.md#optional-retrieval-worker) | Ask Qwen a question and let it find the passage |
| `web/` | `npm run dev` | Generate a local search index, then serve http://localhost:3000, including draft translations and notes |
| `web/` | `npm run build` | Validate, generate rights-filtered search data, and export the static site to `web/out/` |
| `web/` | `npm run lint` | ESLint |
| `web/` | `npm test` | Test UTC daily-passage selection and browser-search ranking |
| `web/` | `npx playwright install --only-shell chromium` | Install the headless browser for the smoke tests. On Linux CI, add `--with-deps`. |
| `web/` | `npm run test:e2e` | After `npm run build`, serve `web/out/` on loopback and test search, bilingual routing, and translation credit in Chromium |

CI is configured to run tests, lint, build, and smoke-test the production export on every push and pull request (`.github/workflows/ci.yml`). A separate `database` job starts a disposable Supabase database, applies every migration, imports the corpus, and runs the access checks in `db/tests/` and the PostgreSQL tests. The reader and Python search use `content/books/analects/`. Alignment and staging replay Git revision `758cc67`, so the migration checks need that commit in local history. For two optional full-source tests, set `MUSHROOM_ZI_MULLER_SOURCE` to a local copy of the archived HTML from that revision.

For local migration tests, save the [Gutenberg UTF-8 download](https://www.gutenberg.org/ebooks/4094.txt.utf-8) unchanged at `content/raw/analects/james-legge.txt`. CI fetches it there and checks its digest against the reviewed mappings. The reader build uses the checked-in book JSON. A successful CI run packages `web/out/` and the static Vercel route configuration in the `mushroom-zi-static-site` release artifact.

The local reader contains 502 bilingual passages using reviewed James Legge translations across all 20 books, with historical IDs preserved and the Book XIV duplicate at 14.37/14.38 reconciled. See the [source migration](docs/corpus-source-migration.md) for provenance, restored passages, and cutover checks.

## Browser search

The home page searches original Chinese, simplified variants, tone-marked pinyin, translations, and attributed scholarly notes. It shows up to five passages with excerpts centered on matching text, author/translator, linked source title when available, and passage citation. Search runs in the browser; the site downloads one generated static text index on the first non-empty query, and the query itself is never sent to a service. Generated Mushroom Zi commentary is excluded.

Development includes local draft translations and scholarly notes for review. Production includes translations and scholarly notes only when their rights status is `public_domain` or `licensed`; originals and their variants remain searchable. The generated file `web/public/search-index.json` is ignored by Git and recreated by the npm lifecycle scripts.

Try `constant perseverance and application` for 1.1 or `the way of the superior man is threefold` for 14.28. The [retrieval design](docs/retrieval.md) records the current and historical fixtures. The [deployment guide](docs/deployment.md) covers release checks.

## Local PostgreSQL projection

Use these PowerShell commands from the repository root with the Python virtual environment active and `psql` on `PATH`. On Windows, `psql.exe` is also available in the PostgreSQL installation's `bin` directory. Set `MUSHROOM_ZI_DATABASE_URL` to the connection string for an empty local database. Use a PostgreSQL password file to keep the password out of the command line and Git. Apply the migration once, then run the importer for each corpus revision.

```powershell
psql --dbname $env:MUSHROOM_ZI_DATABASE_URL --set ON_ERROR_STOP=1 --single-transaction --file db/migrations/0001_corpus_projection.sql
python scripts/project_corpus.py
```

For the PostgreSQL integration tests, set `MUSHROOM_ZI_TEST_DATABASE_URL` to a separate empty, disposable database and run `python -m pytest scripts/test_project_corpus.py`. The database tests skip when the test URL is absent. [Projection contract](docs/data-model.md#local-postgresql-projection)

### Local Supabase bookmarks

With Docker running, use `npx supabase init` once per checkout and then `npx supabase start`. Use the loopback database URL from `npx supabase status` as `MUSHROOM_ZI_DATABASE_URL`. Apply the corpus migration and run the importer as shown above if this database is new. Then apply the bookmarks migration once and run the access checks.

```powershell
psql --dbname $env:MUSHROOM_ZI_DATABASE_URL --set ON_ERROR_STOP=1 --single-transaction --file db/migrations/0002_private_bookmarks.sql
psql --dbname $env:MUSHROOM_ZI_DATABASE_URL --set ON_ERROR_STOP=1 --file db/tests/private_bookmarks.sql
```

The test uses two synthetic accounts and rolls back its fixtures on success. It prints `Private bookmark checks passed`.

For the local reader, set `NEXT_PUBLIC_SUPABASE_URL` to the loopback API URL and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` to the publishable key from `npx supabase status` in the ignored `web/.env.local` file. Start the frontend with `npm --prefix web run dev -- --hostname 127.0.0.1`. Open [Reader account](http://127.0.0.1:3000/#account), create a test account, and save or remove a bookmark on an [example passage](http://127.0.0.1:3000/en/passage/analects.14.28). The local stack has email confirmation disabled.

Return to **Reader account** to reopen passages from **Saved bookmarks**. The newest bookmark appears first. Remove a bookmark on its passage page and return to the list to see the updated state.

Production builds omit account controls when the two public variables are absent. The Playwright account check uses two disposable accounts and requires `MUSHROOM_ZI_TEST_SUPABASE_ADMIN_KEY` in the test process with a loopback API URL and a Supabase-enabled build. Keep the admin key out of `web/.env.local` and frontend configuration.

### Local private passage notes

After importing the corpus into the local Supabase database, apply the notes migration once and run its access checks.

```powershell
psql --dbname $env:MUSHROOM_ZI_DATABASE_URL --set ON_ERROR_STOP=1 --single-transaction --file db/migrations/0003_private_passage_notes.sql
psql --dbname $env:MUSHROOM_ZI_DATABASE_URL --set ON_ERROR_STOP=1 --file db/tests/private_passage_notes.sql
```

Sign in to the local reader and open an [example passage](http://127.0.0.1:3000/en/passage/analects.14.28). In **Private note**, enter and save a note. Switch to the Chinese view to reopen it. Each account has one plain-text note per passage. Use **Delete note** to remove it.

### Local reading progress

After importing the corpus into local Supabase, apply the progress migration once and run its access checks.

```powershell
psql --dbname $env:MUSHROOM_ZI_DATABASE_URL --set ON_ERROR_STOP=1 --single-transaction --file db/migrations/0004_reading_progress.sql
psql --dbname $env:MUSHROOM_ZI_DATABASE_URL --set ON_ERROR_STOP=1 --file db/tests/reading_progress.sql
```

While signed in, open a passage and wait for **Reading position saved**. Return to [Reader account](http://127.0.0.1:3000/#account) and use **Continue reading** to reopen the most recent passage in the language you last viewed. Signed-out reading does not save progress.
