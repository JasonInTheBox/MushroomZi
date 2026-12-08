"""Run with: python -m pytest scripts/test_validate_corpus.py"""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from corpus_models import BookRecord, SourceEdition, SourceRef
from validate_corpus import BOOKS_DIR, build_book_validator, load_json, main, semantic_errors


def make_book(passage_id="analects.01.01", commentary_text="A real note."):
    return {
        "book": {"id": "analects.book.01", "number": 1},
        "passages": [
            {
                "id": passage_id,
                "number": 1,
                "original": {"text": "子曰。學而時習之"},
                "translations": [],
                "commentary": [
                    {"id": "c1", "text": commentary_text, "context": "Work"},
                ],
            }
        ],
    }


class SemanticErrorsTest(unittest.TestCase):
    def check(self, book):
        return semantic_errors(book, Path("book-01.json"), {})

    def test_valid_book_has_no_errors(self):
        self.assertEqual(self.check(make_book()), [])

    def test_placeholder_commentary_is_reported(self):
        errors = self.check(make_book(commentary_text="..."))
        self.assertEqual(len(errors), 1)
        self.assertIn("commentary 'c1' text is still a placeholder", errors[0])

    def test_passage_id_must_match_book_number(self):
        errors = self.check(make_book(passage_id="analects.02.01"))
        self.assertEqual(len(errors), 1)
        self.assertIn("has book number 2", errors[0])


def make_schema_book(commentary):
    source = {"title": "The Analects", "citation": "Book 1, passage 1"}
    return {
        "schemaVersion": 1,
        "book": {"id": "analects.book.01", "number": 1, "title": {"chinese": "學而"}},
        "passages": [{
            "id": "analects.01.01",
            "number": 1,
            "original": {
                "language": "zh", "script": "Hant", "textType": "classical_chinese",
                "text": "子曰。學而時習之", "source": source,
            },
            "translations": [{
                "id": "analects.01.01.en.muller", "language": "en", "text": "Learn and practice.",
                "translator": "A. Charles Muller", "source": source,
                "rights": {"reuseStatus": "licensed", "license": "User-authorized reuse with attribution required"},
            }],
            "commentary": commentary,
            "themes": [],
        }],
    }


class CommentarySchemaTest(unittest.TestCase):
    def setUp(self):
        self.validator = build_book_validator()

    def valid_scholarship(self):
        return {
            "id": "analects.01.01.muller.note.01",
            "kind": "scholarly_interpretation",
            "language": "en",
            "text": "A cited scholarly note.",
            "author": "A. Charles Muller",
            "source": {"title": "The Analects", "citation": "Book 1, passage 1, note 1"},
            "rights": {"reuseStatus": "licensed", "license": "User-authorized reuse with attribution required"},
        }

    def test_scholarly_interpretation_requires_source_and_rights(self):
        missing_source = self.valid_scholarship()
        del missing_source["source"]
        missing_rights = self.valid_scholarship()
        del missing_rights["rights"]
        for item in (missing_source, missing_rights):
            with self.subTest(missing=sorted(set(("source", "rights")) - set(item))):
                self.assertTrue(list(self.validator.iter_errors(make_schema_book([item]))))

    def test_generated_commentary_needs_no_source_rights(self):
        generated = {
            "id": "analects.01.01.explanation.en.generated",
            "kind": "project_explanation", "language": "en", "text": "A modern explanation.",
            "author": "Mushroom Zi (AI-generated)",
        }
        self.assertFalse(list(self.validator.iter_errors(make_schema_book([generated]))))

    def test_cited_user_authorized_muller_material_is_valid(self):
        self.assertFalse(list(self.validator.iter_errors(make_schema_book([self.valid_scholarship()]))))


def test_existing_books_round_trip_without_changing_source_text():
    books = sorted(BOOKS_DIR.glob("book-*.json"))
    assert len(books) == 20
    for path in books:
        raw = load_json(path)
        model = BookRecord.model_validate(raw)
        assert model.model_dump(exclude_unset=True) == raw, path.name
    book14 = BookRecord.model_validate(load_json(BOOKS_DIR / "book-14.json"))
    passage = next(item for item in book14.passages if item.id == "analects.14.28")
    assert "君子道者三" in passage.original.text
    assert [item.translator for item in passage.translations] == ["James Legge"]
    assert "Book XIV, Chapter XXX" in passage.translations[0].source.citation


def test_typed_translation_requires_source_attribution():
    raw = make_schema_book([])
    translation = raw["passages"][0]["translations"][0]
    del translation["source"]["citation"]
    with pytest.raises(ValidationError, match=r"translations\.0\.source\.citation"):
        BookRecord.model_validate(raw)


@pytest.mark.parametrize("change", ["duplicate translation", "duplicate note across books", "blank citation"])
def test_cli_rejects_invalid_corpus(tmp_path, capsys, change):
    book = make_schema_book([])
    passage = book["passages"][0]
    translation = passage["translations"][0]
    note = {
        "id": "note.shared", "kind": "project_explanation", "language": "en",
        "text": "A generated note.", "author": "Mushroom Zi",
    }
    if change == "duplicate translation":
        passage["translations"].append(translation.copy())
    elif change == "duplicate note across books":
        passage["commentary"].append(note)
        other = make_schema_book([note])
        other["book"].update(number=2, id="analects.book.02")
        other["passages"][0].update(id="analects.02.01", translations=[])
        (tmp_path / "book-02.json").write_text(json.dumps(other), encoding="utf-8")
    else:
        translation["source"] = {**translation["source"], "citation": " "}
    (tmp_path / "book-01.json").write_text(json.dumps(book), encoding="utf-8")
    with patch("validate_corpus.BOOKS_DIR", tmp_path):
        assert main() == 1
    error = capsys.readouterr().out
    expected = {
        "duplicate translation": "duplicate translation ID",
        "duplicate note across books": "duplicate commentary ID",
        "blank citation": "translations.0.source.citation",
    }
    assert expected[change] in error


def test_legge_provenance_identifies_edition_and_printed_locator():
    source = SourceEdition.model_validate({
        "id": "analects-legge-gutenberg-4094",
        "title": "The Chinese Classics — Volume 1: Confucian Analects",
        "edition": "Project Gutenberg #4094, updated 2020-12-27",
        "contributors": ["James Legge", "Rick Davis"],
        "url": "https://www.gutenberg.org/ebooks/4094.txt.utf-8",
        "snapshotSha256": "e92780d776ce096aac09e8416a70e1d421d3074de9e35c852c0565b456e42d30",
        "rights": {"status": "public_domain", "basis": "Project Gutenberg lists U.S. public-domain status."},
    })
    locator = {
        "sourceId": source.id, "locator": "Book XIV, Chapter XXX",
        "lineRanges": [{"start": 3120, "end": 3124}],
    }
    ref = SourceRef.model_validate(locator)
    assert ref.source_id == "analects-legge-gutenberg-4094"
    assert ref.locator == "Book XIV, Chapter XXX"
    with pytest.raises(ValidationError, match="end line precedes start line"):
        SourceRef.model_validate({**locator, "lineRanges": [{"start": 3124, "end": 3120}]})
    with pytest.raises(ValidationError, match="ascending and non-overlapping"):
        SourceRef.model_validate({
            **locator, "lineRanges": [{"start": 3120, "end": 3124}, {"start": 3124, "end": 3125}],
        })


if __name__ == "__main__":
    unittest.main()
