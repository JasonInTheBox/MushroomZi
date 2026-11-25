"""Run with: python -m unittest discover -s scripts -p test_search_analects.py -v"""
import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from search_analects import build_index, evaluate, main, search, tokenize


def make_passage(number, original_text, translation=None, commentary=None, variants=None):
    citation = f"Book 1, passage {number}"
    passage_id = f"analects.01.{number:02d}"
    return {
        "id": passage_id,
        "number": number,
        "original": {
            "text": original_text,
            "source": {"title": "The Analects", "citation": citation},
            "variants": variants or {},
        },
        "translations": [
            {
                "language": "en",
                "text": translation,
                "translator": "A. Charles Muller",
                "source": {"title": "The Analects", "citation": citation},
            }
        ] if translation else [],
        "commentary": commentary or [],
    }


def write_book(books_dir, passages):
    path = books_dir / "book-01.json"
    path.write_text(
        json.dumps({"book": {"number": 1}, "passages": passages}, ensure_ascii=False),
        encoding="utf-8",
    )


class SearchAnalectsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.books_dir = Path(self.temp.name)
        write_book(
            self.books_dir,
            [
                make_passage(
                    1,
                    "子曰。學而時習之。",
                    "Learn and practice what you have learned.",
                    [
                        {
                            "kind": "scholarly_interpretation",
                            "language": "en",
                            "text": "Learning becomes durable through practice.",
                            "author": "A. Charles Muller",
                            "source": {
                                "title": "The Analects",
                                "citation": "Book 1, passage 1, inline comment 1",
                            },
                        },
                        {
                            "kind": "project_explanation",
                            "text": "AI generated exclusive phrase.",
                            "author": "Mushroom Zi (AI-generated)",
                        },
                    ],
                    {"simplified": "子曰。学而时习之。"},
                ),
                make_passage(2, "有朋自遠方來。"),
            ],
        )
        self.index = build_index(self.books_dir)

    def tearDown(self):
        self.temp.cleanup()

    def test_chinese_unigrams_and_bigrams(self):
        self.assertTrue({"學", "而", "學而"}.issubset(tokenize("學而")))

    def test_existing_simplified_variant_is_indexed(self):
        results = search(self.index, "学而时习", limit=5)
        self.assertEqual(results[0].passage_id, "analects.01.01")

    def test_exact_match_returns_cited_translation(self):
        results = search(self.index, "learn practice", limit=5)
        self.assertEqual(results[0].passage_id, "analects.01.01")
        self.assertEqual(results[0].evidence.author, "A. Charles Muller")
        self.assertEqual(results[0].evidence.citation, "Book 1, passage 1")

    def test_results_deduplicate_by_passage_and_keep_best_evidence(self):
        results = search(self.index, "practice", limit=5)
        passage_results = [result for result in results if result.passage_id == "analects.01.01"]
        self.assertEqual(len(passage_results), 1)
        self.assertEqual(
            passage_results[0].evidence.field,
            "scholarly_interpretation.en",
        )
        self.assertEqual(
            passage_results[0].evidence.citation,
            "Book 1, passage 1, inline comment 1",
        )
        self.assertEqual(
            passage_results[0].evidence.text,
            "Learning becomes durable through practice.",
        )

    def test_source_only_passage_is_searchable(self):
        results = search(self.index, "有朋")
        self.assertEqual(results[0].passage_id, "analects.01.02")

    def test_empty_or_nonmatching_query_returns_no_results(self):
        self.assertEqual(search(self.index, "   "), [])
        self.assertEqual(search(self.index, "unrelatedword"), [])

    def test_generated_commentary_is_excluded(self):
        self.assertEqual(search(self.index, "AI generated exclusive phrase"), [])

    def test_ties_are_stable(self):
        with tempfile.TemporaryDirectory() as temp:
            books_dir = Path(temp)
            write_book(
                books_dir,
                [
                    make_passage(2, "有朋", "learning practice"),
                    make_passage(1, "學習", "learning practice"),
                ],
            )
            results = search(build_index(books_dir), "learning practice", limit=5)
        self.assertEqual(
            [result.passage_id for result in results],
            ["analects.01.01", "analects.01.02"],
        )

    def test_limit_must_be_positive(self):
        with self.assertRaises(ValueError):
            search(self.index, "learn", limit=0)

    def test_query_cli_prints_cited_result(self):
        output = StringIO()
        with patch("search_analects.BOOKS_DIR", self.books_dir), redirect_stdout(output):
            exit_code = main(["--query", "learn practice", "--limit", "1"])
        self.assertEqual(exit_code, 0)
        self.assertIn("analects.01.01", output.getvalue())
        self.assertIn("Book 1, passage 1", output.getvalue())

    def test_evaluate_reports_hit_at_5_and_mrr(self):
        cases = [
            {
                "query": "learn practice",
                "language": "en",
                "relevant_passage_ids": ["analects.01.01"],
            },
            {
                "query": "unrelatedword",
                "language": "en",
                "relevant_passage_ids": ["analects.01.02"],
            },
        ]
        summary = evaluate(self.index, cases)
        self.assertEqual(summary["query_count"], 2)
        self.assertEqual(summary["hit_at_5"], 0.5)
        self.assertEqual(summary["mrr"], 0.5)
        self.assertEqual(
            [item["first_relevant_rank"] for item in summary["per_query"]],
            [1, None],
        )

    def test_mrr_includes_relevant_passages_beyond_top_5(self):
        with tempfile.TemporaryDirectory() as temp:
            books_dir = Path(temp)
            passages = [
                make_passage(number, f"原文{number}", "common")
                for number in range(1, 6)
            ]
            passages.append(
                make_passage(6, "原文六", "common " + " ".join(f"filler{n}" for n in range(50)))
            )
            write_book(books_dir, passages)
            index = build_index(books_dir)
        summary = evaluate(index, [{
            "query": "common",
            "language": "en",
            "relevant_passage_ids": ["analects.01.06"],
        }])
        self.assertEqual(summary["hit_at_5"], 0.0)
        self.assertAlmostEqual(summary["mrr"], 1 / 6)
        self.assertEqual(summary["per_query"][0]["first_relevant_rank"], 6)

    def test_traditional_query_uses_source_spelling(self):
        fixture_path = Path(__file__).parent / "fixtures" / "search-evaluation.json"
        cases = json.loads(fixture_path.read_text(encoding="utf-8"))
        case = next(case for case in cases if case["query"].startswith("有朋"))
        self.assertEqual(case["language"], "zh-Hant")
        self.assertEqual(case["query"], "有朋自遠方來")

    def test_cli_writes_utf8_when_output_is_redirected(self):
        script = Path(__file__).with_name("search_analects.py")
        commands = (
            (["--evaluate"], "學而時習之"),
            (["--query", "學", "--limit", "1"], "學"),
        )
        for arguments, expected in commands:
            with self.subTest(arguments=arguments):
                result = subprocess.run(
                    [sys.executable, "-X", "utf8=0", str(script), *arguments],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    check=False,
                )
                self.assertEqual(
                    result.returncode,
                    0,
                    result.stderr.decode("ascii", errors="replace"),
                )
                self.assertIn(expected, result.stdout.decode("utf-8"))

    def test_evaluate_cli_prints_metrics(self):
        output = StringIO()
        with redirect_stdout(output):
            exit_code = main(["--evaluate"])
        self.assertEqual(exit_code, 0)
        self.assertIn('"hit_at_5"', output.getvalue())

    def test_build_index_rejects_directory_without_book_files(self):
        with tempfile.TemporaryDirectory() as temp:
            books_dir = Path(temp) / "missing-books"
            with self.assertRaises(FileNotFoundError) as context:
                build_index(books_dir)
        self.assertIn(str(books_dir), str(context.exception))

    def test_evaluate_cli_reports_missing_corpus(self):
        with tempfile.TemporaryDirectory() as temp:
            books_dir = Path(temp) / "missing-books"
            output = StringIO()
            errors = StringIO()
            with patch("search_analects.BOOKS_DIR", books_dir):
                with redirect_stdout(output), redirect_stderr(errors):
                    exit_code = main(["--evaluate"])
        self.assertEqual(exit_code, 1)
        self.assertIn("No book JSON files found", errors.getvalue())
        self.assertIn(str(books_dir), errors.getvalue())
        self.assertNotIn('"hit_at_5"', output.getvalue())


if __name__ == "__main__":
    unittest.main()
