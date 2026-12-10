"""Load the validated Analects JSON into a private PostgreSQL projection."""
import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from corpus_models import is_publishable
from validate_corpus import BOOKS_DIR, PROJECT_ROOT, book_errors, build_book_validator, load_json

MIGRATION = PROJECT_ROOT / "db" / "migrations" / "0001_corpus_projection.sql"
PIPELINE_VERSION = 1
SCRIPTS = {"en": "Latn", "zh": "Hant", "zh-Hant": "Hant", "zh-Hans": "Hans", "zh-Latn-pinyin": "Latn"}


def load_books(directory: Path) -> list[dict]:
    paths = sorted(directory.glob("book-*.json"))
    if {path.name for path in paths} != {f"book-{number:02}.json" for number in range(1, 21)}:
        raise ValueError("A corpus release must contain all 20 books")

    validator = build_book_validator()
    seen_ids = {}
    books = []
    for path in paths:
        book = load_json(path)
        errors = book_errors(book, path, validator, seen_ids)
        if errors:
            raise ValueError("\n".join(errors))
        books.append(book)
    return books


def content_row(passage_id, item, kind, *, inherited_source=None, suffix=None, language=None):
    language = language or item["language"]
    body = item["text"]
    source = inherited_source or item.get("source")
    rights = item.get("rights")
    is_original = kind in {"original", "original_variant"}
    metadata = {key: item[key] for key in ("textType", "context") if key in item}
    if suffix in {"hans", "pinyin"}:
        metadata["variant"] = suffix
    return (
        f"{passage_id}.{suffix}" if suffix else item["id"], passage_id, kind, language, SCRIPTS[language], body,
        item.get("translator") or item.get("author"), Jsonb(source) if source else None,
        Jsonb(rights) if rights else None, Jsonb(metadata), hashlib.sha256(body.encode("utf-8")).hexdigest(),
        is_original or (kind in {"translation", "scholarly_interpretation"} and is_publishable(item)),
    )


def passage_content(passage):
    passage_id = passage["id"]
    original = passage["original"]
    yield content_row(passage_id, original, "original", suffix="original")
    variants = original.get("variants", {})
    for key, suffix, language in (("simplified", "hans", "zh-Hans"), ("pinyin", "pinyin", "zh-Latn-pinyin")):
        if key in variants:
            yield content_row(passage_id, {"text": variants[key]}, "original_variant",
                              inherited_source=original["source"], suffix=suffix, language=language)
    for item in passage["translations"]:
        yield content_row(passage_id, item, "translation")
    for item in passage["commentary"]:
        yield content_row(passage_id, item, item["kind"])


def project_corpus(conn, books: list[dict]) -> tuple[str, bool]:
    """Apply one validated corpus snapshot atomically and return its ID and whether it changed."""
    encoded = json.dumps(books, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    release_id = f"v{PIPELINE_VERSION}-{digest}"
    book_rows, chapter_rows, passage_rows, content_rows = [], [], [], []
    for record in books:
        book = record["book"]
        chapter_id = f"{book['id']}.main"
        book_rows.append((book["id"], book["number"], Jsonb(book["title"])))
        chapter_rows.append((chapter_id, book["id"]))
        for passage in record["passages"]:
            passage_rows.append((passage["id"], chapter_id, passage["number"], passage["themes"]))
            content_rows.extend(passage_content(passage))

    # V1 validates IDs per record kind, but the projection uses one content keyspace.
    content_ids = Counter(row[0] for row in content_rows)
    for content_id, count in content_ids.items():
        if count > 1:
            raise ValueError(f"duplicate projected content ID: {content_id}")

    with conn.transaction(), conn.cursor() as cur:
        # The lock serializes the active-release check and publish step across importers.
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('mushroom-zi/corpus'))")
        cur.execute("SELECT id FROM corpus.corpus_release WHERE active")
        if cur.fetchone() == (release_id,):
            return release_id, False

        cur.executemany("""
            INSERT INTO corpus.books (id, work_id, number, title) VALUES (%s, 'analects', %s, %s)
            ON CONFLICT (id) DO UPDATE SET number = EXCLUDED.number, title = EXCLUDED.title
        """, book_rows)
        cur.executemany("""
            INSERT INTO corpus.chapters (id, book_id, number) VALUES (%s, %s, 1)
            ON CONFLICT (id) DO NOTHING
        """, chapter_rows)
        cur.executemany("""
            INSERT INTO corpus.passages (id, chapter_id, number, themes) VALUES (%s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET chapter_id = EXCLUDED.chapter_id, number = EXCLUDED.number,
                themes = EXCLUDED.themes, retired_at = NULL
        """, passage_rows)
        cur.execute("""
            UPDATE corpus.passage_content SET retired_at = now(), is_publishable = false
            WHERE retired_at IS NULL AND NOT (id = ANY(%s::text[]))
        """, (list(content_ids),))
        cur.executemany("""
            INSERT INTO corpus.passage_content
                (id, passage_id, kind, language, script, body, contributor, source,
                 effective_rights, metadata, content_hash, is_publishable)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET passage_id = EXCLUDED.passage_id, kind = EXCLUDED.kind,
                language = EXCLUDED.language, script = EXCLUDED.script, body = EXCLUDED.body,
                contributor = EXCLUDED.contributor, source = EXCLUDED.source,
                effective_rights = EXCLUDED.effective_rights, metadata = EXCLUDED.metadata,
                content_hash = EXCLUDED.content_hash, is_publishable = EXCLUDED.is_publishable, retired_at = NULL
        """, content_rows)
        cur.execute("""
            UPDATE corpus.passages SET retired_at = now()
            WHERE retired_at IS NULL AND NOT (id = ANY(%s::text[]))
        """, ([row[0] for row in passage_rows],))
        cur.execute("UPDATE corpus.corpus_release SET active = false WHERE active")
        cur.execute("""
            INSERT INTO corpus.corpus_release (id, input_sha256, pipeline_version, active) VALUES (%s, %s, %s, true)
            ON CONFLICT (id) DO UPDATE SET active = true
        """, (release_id, digest, PIPELINE_VERSION))
    return release_id, True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    url = os.environ.get("MUSHROOM_ZI_DATABASE_URL")
    if not url:
        parser.error("set MUSHROOM_ZI_DATABASE_URL to the PostgreSQL projection database")
    try:
        books = load_books(BOOKS_DIR)
        try:
            conn = psycopg.connect(url, connect_timeout=5)
        except psycopg.Error:
            print("Could not connect to PostgreSQL. Check MUSHROOM_ZI_DATABASE_URL and server availability.",
                  file=sys.stderr)
            return 1
        with conn:
            release_id, changed = project_corpus(conn, books)
    except (OSError, ValueError, psycopg.Error) as exc:
        print(f"Corpus projection failed: {exc}", file=sys.stderr)
        return 1
    action = "Activated" if changed else "Already active"
    print(f"{action}: {release_id} ({len(books)} books, {sum(len(book['passages']) for book in books)} passages)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
