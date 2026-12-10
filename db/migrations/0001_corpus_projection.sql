CREATE SCHEMA corpus;
REVOKE ALL ON SCHEMA corpus FROM PUBLIC;

CREATE TABLE corpus.books (
    id text PRIMARY KEY CHECK (id ~ '^analects\.book\.[0-9]{2}$'),
    work_id text NOT NULL CHECK (work_id = 'analects'),
    number integer NOT NULL CHECK (number BETWEEN 1 AND 20),
    title jsonb NOT NULL CHECK (jsonb_typeof(title) = 'object'),
    UNIQUE (work_id, number)
);

CREATE TABLE corpus.chapters (
    id text PRIMARY KEY,
    book_id text NOT NULL REFERENCES corpus.books (id),
    number integer NOT NULL CHECK (number > 0),
    UNIQUE (book_id, number)
);

CREATE TABLE corpus.passages (
    id text PRIMARY KEY CHECK (id ~ '^analects\.[0-9]{2}\.[0-9]{2}$'),
    chapter_id text NOT NULL REFERENCES corpus.chapters (id),
    number integer NOT NULL CHECK (number > 0),
    themes text[] NOT NULL,
    retired_at timestamptz,
    UNIQUE (chapter_id, number)
);

CREATE TABLE corpus.passage_content (
    id text PRIMARY KEY,
    passage_id text NOT NULL REFERENCES corpus.passages (id),
    kind text NOT NULL CHECK (kind IN (
        'original', 'original_variant', 'translation', 'scholarly_interpretation',
        'project_explanation', 'modern_application'
    )),
    language text NOT NULL CHECK (language IN ('zh', 'zh-Hant', 'zh-Hans', 'zh-Latn-pinyin', 'en')),
    script text NOT NULL CHECK (script IN ('Hant', 'Hans', 'Latn')),
    body text NOT NULL CHECK (length(btrim(body)) > 0),
    contributor text,
    source jsonb CHECK (jsonb_typeof(source) = 'object'),
    effective_rights jsonb CHECK (jsonb_typeof(effective_rights) = 'object'),
    metadata jsonb NOT NULL CHECK (jsonb_typeof(metadata) = 'object'),
    content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    is_publishable boolean NOT NULL,
    retired_at timestamptz,
    CHECK (kind NOT IN ('original', 'original_variant', 'translation', 'scholarly_interpretation')
        OR source IS NOT NULL),
    CHECK (kind NOT IN ('translation', 'scholarly_interpretation')
        OR (contributor IS NOT NULL AND effective_rights IS NOT NULL)),
    CHECK (NOT is_publishable OR (retired_at IS NULL AND (
        kind IN ('original', 'original_variant') OR (
            kind IN ('translation', 'scholarly_interpretation') AND
            COALESCE(effective_rights->>'reuseStatus' IN ('public_domain', 'licensed'), false)
        )
    )))
);

CREATE UNIQUE INDEX passage_content_one_original ON corpus.passage_content (passage_id)
    WHERE kind = 'original' AND retired_at IS NULL;
CREATE INDEX passage_content_by_passage ON corpus.passage_content (passage_id, kind, language);

CREATE TABLE corpus.corpus_release (
    id text PRIMARY KEY,
    input_sha256 text NOT NULL CHECK (input_sha256 ~ '^[0-9a-f]{64}$'),
    pipeline_version integer NOT NULL CHECK (pipeline_version > 0),
    published_at timestamptz NOT NULL DEFAULT now(),
    active boolean NOT NULL,
    UNIQUE (pipeline_version, input_sha256)
);

CREATE UNIQUE INDEX corpus_release_one_active ON corpus.corpus_release (active) WHERE active;
