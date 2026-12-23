# Corpus, runtime schema and ingestion

**Status:** The v1 JSON projects into a local PostgreSQL `corpus` schema. Private bookmarks, passage notes, and reading progress use local Supabase Auth and row-level access policies. The v2 editorial shape and the remaining hosted runtime contracts are proposed.

The validator CLI and legacy writer first check the version 1 JSON Schema, then validate the typed Python records in `scripts/corpus_models.py`. The JSON Schema preserves the existing file contract. The Python layer checks meaningful attribution and HTTP(S) links, and the corpus pass checks duplicate IDs and file relationships. The new `SourceEdition` and `SourceRef` models validate source metadata for future imports. A reference can record multiple ascending, non-overlapping line ranges with 1-based inclusive endpoints.

Local and CI compatibility tests use the v1 projection. The [Legge cutover](corpus-source-migration.md) preserves all passage IDs, with 488 distinct Legge translation IDs and the existing Muller ID for 14.37. Historical notes keep their own eligibility. Preserve the UTC selection rule for eligible passages. If the public eligibility pool is empty, show the reader and catalog without the daily card.

## Local PostgreSQL projection

- [`db/migrations/0001_corpus_projection.sql`](../db/migrations/0001_corpus_projection.sql) creates the books, chapters, passages, passage content, and release tables in the private `corpus` schema. V1 source citations, rights, and commentary context are preserved in JSONB fields. The separate source catalog belongs to the v2 contract.
- [`scripts/project_corpus.py`](../scripts/project_corpus.py) validates all 20 JSON files before connecting. It derives the release ID from a SHA-256 of the canonical JSON and a pipeline version, then acquires a transaction-scoped lock before applying the snapshot. It preserves editorial IDs, retires absent rows, and switches the active release in the same transaction. Replaying the active snapshot returns the same ID with no data writes. Release rows identify imported snapshots. The content tables hold the current projection and withdrawn rows.
- The content table stores exact text and a SHA-256 of its UTF-8 bytes. Publication flags follow the existing browser policy. Generated commentary stays in the private schema with publication disabled.

The reconciled projection contains 20 books, 20 chapters, 502 passages and 1,219 content rows. Passage numbers identify links. Sorting by number alone would misplace supplemental ID 14.46, which follows 14.11 in the reader. PostgreSQL integration checks cover repeat imports, withdrawal, restoration, and rollback after a write fails. CI runs them with the row-level access checks in `db/tests/`. [Local commands](../README.md#local-postgresql-projection)

## Private bookmarks

[`0002_private_bookmarks.sql`](../db/migrations/0002_private_bookmarks.sql) creates `public.bookmarks` for use through the Supabase Data API. The corpus remains in its private schema. A signed-in client can insert just `passage_id`, and `auth.uid()` supplies the owner. The composite key permits one bookmark per account and passage. Row-level policies limit reads, inserts, and deletes to the owner. The client has no update privilege. Account deletion cascades to its bookmarks, and corpus passage retirement preserves bookmark links.

[`private_bookmarks.sql`](../db/tests/private_bookmarks.sql) tests owner access and denial for a second account and the anonymous role. It also checks duplicate and missing-passage handling, account deletion, and the private corpus boundary. Run it against the local Supabase database as its migration owner. [Local commands](../README.md#local-supabase-bookmarks)

The static reader uses a browser Supabase session and the publishable key to check and change bookmark state. The client scopes queries to the signed-in user and passage, and PostgreSQL independently enforces ownership. English and Chinese pages share the same passage ID and bookmark row. Builds without Supabase configuration hide the account and bookmark controls.

The homepage reads the signed-in reader's bookmark IDs in descending creation order and matches them to passage references and available language links from the static corpus. A bookmark whose passage is absent from the published reader appears as unavailable. The list uses the existing policies and shares the same table as the passage controls.

## Private passage notes

[`0003_private_passage_notes.sql`](../db/migrations/0003_private_passage_notes.sql) adds `public.notes`. The composite primary key `(user_id, passage_id)` enforces one note per reader and passage and lets the browser create or edit it in one atomic write. The body is plain text, must contain non-whitespace text, and is limited to 4,000 characters. Both language views use the same passage ID. PostgreSQL enforces ownership for every operation and deletes notes when their account is deleted. [Local SQL checks](../db/tests/private_passage_notes.sql)

## Private reading progress

[`0004_reading_progress.sql`](../db/migrations/0004_reading_progress.sql) stores one position per account and book. Opening a passage while signed in updates that book's position and language. The database write function verifies the session, derives the book from the active passage in the private corpus, and timestamps the atomic update. Authenticated clients can read only their own positions and write through the function. The homepage selects the most recent available position from the static corpus and falls back to Chinese if the English route is unavailable. [Local SQL checks](../db/tests/reading_progress.sql)

## Canonical editorial contract

| Record | Required core fields and constraints |
|---|---|
| Work / Book / Chapter | `Work {id,title}` identifies a whole text. `Book {id,workId,number,title}` preserves `analects.book.NN`. `Chapter {id,bookId,number,title?}` is a subdivision. The existing 20 Analects books already correspond to named chapters, so use one implicit chapter per existing book with deterministic ID `analects.book.NN.main`. Introduce explicit chapters for editions that need them. Titles carry Chinese and optional English/pinyin. |
| Passage | `{id,chapterId,number,original,translations[],commentary[],themes[]}`. Preserve `analects.NN.NN`, order separately, and record printed source labels separately. Require one original and allow zero translations. Translation/commentary IDs are keyed by stable editorial identity, globally unique within their record class. Preserve existing IDs. Validate chapter-local order uniqueness and known theme identifiers. |
| Original and variants | `{id,language:"zh",script:"Hant",textType:"classical_chinese",text,sourceRef,variants?}`. Stable ID `{passageId}.original`. Give simplified and pinyin variants fixed suffixes `.hans` and `.pinyin`. Preserve exact sourced punctuation. A variant records transformation method, review status and inherited or separate rights. Pinyin uses Latin script with a romanization tag. |
| Translation | `{id,language,script,text,translator,sourceRef,rightsOverride?}`; language tags include `en`, `zh-Hans`, `zh-Hant`. Translator and source locator required. Keep translations of the same passage/locale from different editions independently addressable. |
| Commentary | `{id,kind,language,script,text,author,sourceRef?,generation?,context?}`. Scholarly interpretation requires attributed source and rights. Generated explanations and modern applications require `generation {generator,reviewStatus,generatedAt?,revision?}`. Represent unknown legacy metadata as `generator:"unknown",reviewStatus:"legacy_unverified"` and omit unknown timestamps/revisions. Preserve the items and generated labels in the compatibility projection. Keep generated commentary out of authoritative retrieval. |
| Source and edition | `{id,title,edition?,contributors[],url?,snapshotRef?,rights}` plus per-item `sourceRef {sourceId,locator,printedLabel?}`. One source row identifies an edition/revision. Keep source checksum where known. Require vetted HTTP(S) links. |
| Rights | `{status,basis,reference?,notes?}`. Statuses `public_domain`, `licensed`, `permission_required`, `unverified`. Record scope such as public display and derived retrieval. Require evidence for license-based release, track prior user reuse assumption as its own basis, and distinguish verified permission from the assumption. Passages can remain visible with unavailable editions omitted. |

An editorial ID identifies the item and survives corrections; an evidence hash identifies specific text. Shape a reviewed v2 fixture and derive its JSON Schema from Pydantic where practical. Keep v1 JSON Schema as compatibility validation until all readers and source tests pass on the new projection. Pydantic validates types and record variants with explicit checks for blank text, URLs and cross-file IDs. Database constraints protect shared state when writes occur concurrently or through other clients.

### Example mapping

This abbreviated original-only example uses the known 1.1 locator and a proposed source ID. It shows an excerpt of the original and omits the other content rows.

```json
{
  "id": "analects.01.01",
  "chapterId": "analects.book.01.main",
  "number": 1,
  "original": {
    "id": "analects.01.01.original",
    "language": "zh",
    "script": "Hant",
    "textType": "classical_chinese",
    "text": "子曰。學而時習之、不亦說乎。",
    "sourceRef": {"sourceId": "analects-muller-web", "locator": "Book 1, passage 1"}
  },
  "translations": [],
  "commentary": [],
  "themes": []
}
```

The importer resolves the source ID and effective rights, creates a `passages` row plus an original `passage_content` row, derives the search document `analects.01.01.original#whole`, and stores a pinned-revision embedding. An API citation carries that evidence identity, text hash, source locator and passage link. The browser renders its source/quote/citation fields using the generated API type. Existing English content would take its own content row, document and vector through the same flow.

The example depicts the existing Chinese edition. A Legge translation has a distinct ID and source reference even when it points to the same passage. Its printed chapter number, raw span and file digest trace back to the local Gutenberg snapshot. The corpus release records the source/mapping revision independently of the schema version. CTP is a comparison reference.

## PostgreSQL contracts

Abbreviations: `t` = text, `ts` = timestamptz, `i` = integer, `b` = boolean, `j` = jsonb. Columns are required unless marked `?`. Define text domains/checks for stable IDs and known enumerations, and use `now()` defaults for creation timestamps. FK indexes follow join and RLS paths. SQL lives in versioned migrations, with generated LangGraph tables tracked through pinned migration/upgrade procedures.

| Table | Columns and keys | Constraints, indexes and lifecycle |
|---|---|---|
| `books` | `id t PK, work_id t, number i, title j` | Unique (work_id,number). Review removal; restrict parent deletion. |
| `chapters` | `id t PK, book_id t FK, number i, title j?` | Unique (book_id,number). Restrict while passages exist. |
| `passages` | `id t PK, chapter_id t FK, number i, themes t[], retired_at ts?` | Unique (chapter_id,number); GIN themes if filtering warrants. Archive IDs on withdrawal or map merged IDs explicitly. Restrict deletion while referenced by user data. |
| `sources` | `id t PK, title t, edition t?, contributors j, url t?, snapshot_hash t?, rights_status t, rights_basis t, rights_ref t?, rights_scope j` | Restrict while cited. On rights change withdraw affected projections and caches. |
| `passage_content` | `id t PK, passage_id t FK, source_id t? FK, kind t, language t, script t, body t, contributor t?, locator t?, metadata j, effective_rights j, is_publishable b, content_hash t, retired_at ts?` | Kind-specific source checks; partial unique original per passage; index (passage_id,kind,language), source FK. Variants and notes have separate rows. Public read uses approved and active content only. |
| `corpus_release` | `id t PK, input_sha256 t, pipeline_version t, published_at ts, active b` | One active row via partial unique index; release ID identifies the validated snapshot. |
| `search_documents` | `release_id t FK, id t, content_id t FK, chunk_key t, start_offset i, end_offset i, input_hash t, body t`; PK (release_id,id) | Unique (release_id,content_id,chunk_key). Check unicode codepoint span, nonempty body; index content FK. Cascade from removed release; access via retrieval role. |
| `embeddings` | `release_id t, document_id t, model_revision t, input_hash t, value vector(1024), created_at ts`; PK (release_id,document_id,model_revision); composite FK to search documents | Cascade from document. SQL exact cosine first. Filter by active release, eligible content and revision. Add cosine HNSW only after experiment. |
| `profiles` | `user_id uuid PK FK → auth.users, display_name t?, locale t, created_at ts, updated_at ts` | Owner only. Cascade on account removal. |
| `bookmarks` | `user_id uuid FK → auth.users, passage_id t FK, created_at ts`; PK (user_id,passage_id) | Owner only; index passage FK; user cascade, passage retirement preserves bookmark. |
| `reading_progress` | `user_id uuid FK, book_id t FK, passage_id t FK, language t, updated_at ts`; PK (user_id, book_id) | Owner only, user cascade. The write function derives the book from the passage. Book and passage foreign keys are indexed. |
| `notes` | `user_id uuid FK, passage_id t FK, body t`; PK (user_id, passage_id) | Owner only, bounded plain text, index on passage FK, user cascade. |
| `conversations` | `id uuid PK, user_id uuid FK, created_at ts, updated_at ts, deleted_at ts?, active_turn_id uuid?, lease_until ts?, lease_version bigint` | Owner-scoped API access, index (user_id,updated_at,id). Increment lease version per claim under a row lock and check it on completion. Deletion removes the row, cascades to messages and purges the in-memory checkpoint. `deleted_at` only hides rows from before `0006_purge_deleted_conversations.sql`. |
| `messages` | `id uuid PK, conversation_id uuid FK, turn_id uuid, sequence i, role t, status t, body t?, request_hash t?, citations j, created_at ts` | Unique (conversation_id,sequence) and (conversation_id,turn_id,role). Store a request hash with the user row and compare it on retry. Member access through conversation ownership. Cascade from conversation. Final completion stores the validated answer and citation JSON with source IDs, hash and release. Recheck current rights before rendering verbatim quotations. |
| Restricted graph storage | Private schema. Pinned checkpointer owns `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` and migrations bookkeeping. App mapping `graph_threads {conversation_id uuid PK FK, thread_id t UNIQUE, graph_revision t, completed_sequence i, updated_at ts}`. | Match checkpointer keys by thread ID, namespace and checkpoint ID/version as applicable. Only the graph role can access raw state. Owner check precedes mapping; deletion worker purges the thread via the saver and verifies removal before deleting the mapping. |

```mermaid
erDiagram
  BOOKS ||--|{ CHAPTERS : contains
  CHAPTERS ||--|{ PASSAGES : contains
  PASSAGES ||--|{ PASSAGE_CONTENT : has
  SOURCES o|--o{ PASSAGE_CONTENT : supplies
  PASSAGE_CONTENT ||--o{ SEARCH_DOCUMENTS : derives
  CORPUS_RELEASE ||--o{ SEARCH_DOCUMENTS : versions
  SEARCH_DOCUMENTS ||--o{ EMBEDDINGS : indexes
  AUTH_USERS ||--o| PROFILES : owns
  AUTH_USERS ||--o{ BOOKMARKS : owns
  AUTH_USERS ||--o{ NOTES : owns
  AUTH_USERS ||--o{ READING_PROGRESS : owns
  AUTH_USERS ||--o{ CONVERSATIONS : owns
  PASSAGES ||--o{ BOOKMARKS : saved
  PASSAGES ||--o{ NOTES : annotated
  PASSAGES ||--o{ READING_PROGRESS : locates
  BOOKS ||--o{ READING_PROGRESS : tracks
  CONVERSATIONS ||--o{ MESSAGES : has
  CONVERSATIONS ||--o| GRAPH_THREADS : resumes
```

Auth FKs point to `auth.users(id)`. Grant client scopes by table/operation. For account CRUD, use owner RLS with `USING` and `WITH CHECK` derived from `auth.uid()`. Message reads and writes (if using user-scoped RPCs) check ownership through the parent. Keep conversation writes server-controlled and require independently verified ownership. Keep drafts, embeddings and workflow internals in schemas outside the browser Data API. Corpus editor and migration roles are separate from runtime roles. [Supabase RLS reference](https://supabase.com/docs/guides/database/postgres/row-level-security)

## Reproducible ingestion

```mermaid
flowchart LR
  J[Git JSON and reviewed sources] --> P[Pydantic and cross-file checks]
  P --> H[Stable IDs, rights projection, normalized input hashes]
  H --> S[Stage release separately from serving tables]
  S --> D[Generate lexical docs and reusable vector inputs]
  D --> V[Embed changed inputs and validate coverage]
  V --> T[Test, then atomically upsert and activate release]
  T --> Q[Runtime filters and retrieval]
```

Normalize search strings separately. Hash a canonical serialization of the exact embedding input and preprocessing version. Vector reuse keys also include model revision and dimension. Hash source text separately for quotation validation. Dry-run reports add/edit/withdraw and permission deltas. Stage validated rows/documents/vectors outside serving tables. In one transaction take the publication lock, verify the expected prior release, upsert shared rows by ID, retire withdrawn rows, copy staged documents and vectors, and activate the pointer. The API reads the active release and dependent rows in one snapshot and checks the revision before a citation is finalized. Canceling or failing leaves the prior release active. Retry by deterministic release identity or discard failed staging after inspection. Reuse compatible vector encodings only when hashes match.

Ordinary removals retire content and preserve links or tombstones. Rights withdrawals immediately suppress access to affected evidence across active and prior releases, with no stale-index fallback for that evidence. Regenerate static artifacts and invalidate previous deploys as applicable. Historical response text may itself contain quoted material, so apply the deletion/redaction policy to impacted answer content as well as citation fields. Backups and restore procedures must respect deletions and rights revocation. The first four migrations cover corpus projection, private bookmarks, private passage notes, and reading progress. Later migrations add the remaining account features, vectors, and state. [pgvector reference](https://github.com/pgvector/pgvector)
