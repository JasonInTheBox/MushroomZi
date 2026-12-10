"""Integration checks against a disposable PostgreSQL database."""
import os

import psycopg
import pytest

from project_corpus import MIGRATION, load_books, main, project_corpus
from validate_corpus import BOOKS_DIR


@pytest.fixture
def db():
    url = os.environ.get("MUSHROOM_ZI_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set MUSHROOM_ZI_TEST_DATABASE_URL to a disposable PostgreSQL database")
    with psycopg.connect(url, connect_timeout=5) as conn:
        with conn.transaction(force_rollback=True):
            conn.execute(MIGRATION.read_text(encoding="utf-8"))
            yield conn


def counts(db):
    return dict(db.execute("SELECT kind, count(*) FROM corpus.passage_content GROUP BY kind"))


def test_full_projection_preserves_attribution_and_replays_without_writes(db):
    books = load_books(BOOKS_DIR)
    release, changed = project_corpus(db, books)
    assert changed
    assert db.execute("SELECT count(*) FROM corpus.books").fetchone() == (20,)
    assert db.execute("SELECT count(*) FROM corpus.chapters").fetchone() == (20,)
    assert db.execute("SELECT count(*) FROM corpus.passages").fetchone() == (489,)
    assert counts(db) == {"original": 489, "translation": 489, "original_variant": 2,
                          "scholarly_interpretation": 93, "project_explanation": 4, "modern_application": 4}
    assert db.execute("SELECT count(*) FROM corpus.passage_content WHERE is_publishable").fetchone() == (1073,)
    assert db.execute("""
        SELECT kind, language, contributor, source->>'citation'
        FROM corpus.passage_content WHERE passage_id = 'analects.14.28' ORDER BY kind
    """).fetchall() == [
        ("original", "zh", None, "Book 14, passage 28"),
        ("translation", "en", "James Legge", "Book XIV, Chapter XXX (occurrence 1)"),
    ]
    assert db.execute("""
        SELECT contributor FROM corpus.passage_content
        WHERE passage_id = 'analects.14.37' AND kind = 'translation'
    """).fetchone() == ("A. Charles Muller",)
    assert project_corpus(db, books) == (release, False)
    assert db.execute("SELECT id, active FROM corpus.corpus_release").fetchall() == [(release, True)]


def test_withdrawal_and_failed_update_preserve_the_active_release(db):
    books = load_books(BOOKS_DIR)
    initial, _ = project_corpus(db, books)
    first = books[0]["passages"][0]
    book14 = next(book for book in books if book["book"]["number"] == 14)
    passage = next(item for item in book14["passages"] if item["id"] == "analects.14.28")
    translation = passage["translations"].pop()
    withdrawn, _ = project_corpus(db, books)
    assert withdrawn != initial
    assert db.execute("""
        SELECT retired_at IS NOT NULL, is_publishable FROM corpus.passage_content WHERE id = %s
    """, (translation["id"],)).fetchone() == (True, False)

    original_text = first["original"]["text"]
    first["original"]["text"] += "。"
    passage["translations"].append(translation)
    db.execute("""ALTER TABLE corpus.passage_content ADD CONSTRAINT synthetic_write_failure
                   CHECK (id <> 'analects.14.28.en.legge-gutenberg-4094') NOT VALID""")
    with pytest.raises(psycopg.errors.CheckViolation):
        project_corpus(db, books)
    assert db.execute("SELECT id FROM corpus.corpus_release WHERE active").fetchone() == (withdrawn,)
    assert db.execute("SELECT body FROM corpus.passage_content WHERE id = %s",
                      (first["id"] + ".original",)).fetchone() == (original_text,)
    assert db.execute("SELECT retired_at IS NOT NULL FROM corpus.passage_content WHERE id = %s",
                      (translation["id"],)).fetchone() == (True,)

    db.execute("ALTER TABLE corpus.passage_content DROP CONSTRAINT synthetic_write_failure")
    first["original"]["text"] = original_text
    assert project_corpus(db, books) == (initial, True)
    assert db.execute("SELECT retired_at, is_publishable FROM corpus.passage_content WHERE id = %s",
                      (translation["id"],)).fetchone() == (None, True)
    assert db.execute("SELECT count(*) FROM corpus.corpus_release").fetchone() == (2,)


def test_missing_book_is_rejected_before_ingestion(tmp_path):
    source = BOOKS_DIR / "book-01.json"
    (tmp_path / source.name).write_bytes(source.read_bytes())
    with pytest.raises(ValueError, match="all 20 books"):
        load_books(tmp_path)


def test_conflicting_content_ids_fail_before_opening_a_transaction():
    books = load_books(BOOKS_DIR)
    passage = books[0]["passages"][0]
    passage["commentary"].append({
        "id": passage["id"] + ".original", "kind": "project_explanation", "language": "en",
        "text": "Conflicting fixture", "author": "Mushroom Zi",
    })
    with pytest.raises(ValueError, match=r"duplicate projected content ID: analects\.01\.01\.original"):
        project_corpus(None, books)


def test_cli_connection_failure_does_not_print_credentials(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["project_corpus.py"])
    monkeypatch.setenv("MUSHROOM_ZI_DATABASE_URL", "postgresql://example:sample-password%invalid@localhost/test")
    assert main() == 1
    assert "sample-password" not in capsys.readouterr().err
