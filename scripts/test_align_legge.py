import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from align_legge import build_alignment, comparison_text, load_alignment_books, render_markdown
from parse_legge import SOURCE_PATH, parse_legge


@pytest.fixture(scope="module")
def report():
    books = load_alignment_books()
    extraction = parse_legge(SOURCE_PATH.read_bytes())
    return build_alignment(extraction, books)


def test_comparison_ignores_wrapping_and_documented_variants():
    assert comparison_text("【二\n節】子曰、爲政。不亦説乎。") == "子曰為政不亦說乎"


def test_key_examples_preserve_passage_ids_and_printed_source_labels(report):
    rows = {row["passageId"]: row for row in report["passages"]}
    units = {unit["headingLine"]: unit for unit in report["sourceUnits"]}
    one = rows["analects.01.01"]
    assert one["status"] == "direct_candidate"
    assert one["candidates"][0]["chineseHeadings"] == [93]
    assert one["candidates"][0]["englishHeadings"] == [96]

    merged = rows["analects.14.26"]
    assert merged["status"] == "review"
    assert merged["candidates"][0]["method"] == "adjacent_exact"
    assert [units[line]["printedLabel"] for line in merged["candidates"][0]["englishHeadings"]] == [
        "XXVII", "XXVIII"
    ]

    source_only = rows["analects.14.28"]
    assert source_only["existingTranslationCount"] == 0
    assert source_only["status"] == "direct_candidate"
    assert source_only["candidates"][0]["englishHeadings"] == [3120]
    assert units[3120]["printedLabel"] == "XXX"
    assert units[3120]["lineRanges"] == [{"start": 3120, "end": 3124}]


def test_exact_evidence_does_not_clear_ambiguous_ids_or_boundaries(report):
    rows = {row["passageId"]: row for row in report["passages"]}
    repeated_label = rows["analects.02.17"]
    assert repeated_label["status"] == "review"
    assert repeated_label["candidates"][0]["englishHeadings"] == []
    for passage_id in ("analects.14.37", "analects.14.38"):
        assert rows[passage_id]["status"] == "review"
        assert "Repeated canonical text" in rows[passage_id]["reason"]
    partial = rows["analects.03.12"]
    assert partial["status"] == "review"
    assert partial["candidates"][0]["method"] == "contained"
    assert partial["candidates"][0]["chineseHeadings"] == [492]
    assert partial["candidates"][0]["englishHeadings"] == []


def test_report_accounts_for_every_passage_and_source_unit(report):
    assert len({row["passageId"] for row in report["passages"]}) == 489
    units = {unit["headingLine"]: unit for unit in report["sourceUnits"]}
    assert len(units) == 992
    assert report["snapshotSha256"] == hashlib.sha256(SOURCE_PATH.read_bytes()).hexdigest()
    for row in report["passages"]:
        for candidate in row["candidates"]:
            for field, language in (("chineseHeadings", "zh-Hant"), ("englishHeadings", "en")):
                for line in candidate[field]:
                    assert units[line]["language"] == language
                    assert row["passageId"] in units[line]["passageIds"]


def test_fallback_surfaces_shared_units_and_transposed_text_for_review(report):
    rows = {row["passageId"]: row for row in report["passages"]}
    for passage_id, heading in (("analects.13.10", 2706), ("analects.15.01", 3264), ("analects.17.06", 3856)):
        row = rows[passage_id]
        assert row["status"] == "review"
        assert row["candidates"][0]["chineseHeadings"] == [heading]
        assert row["candidates"][0]["englishHeadings"] == []
    assert rows["analects.17.07"]["status"] == "review"
    assert "Possible change in passage order" in rows["analects.17.07"]["reason"]


def test_markdown_identifies_unresolved_passages_and_unassigned_sources(report):
    markdown = render_markdown(report)
    assert "## Source units without a proposal" in markdown
    for row in report["passages"]:
        assert f"`{row['passageId']}`" in markdown
    for unit in report["sourceUnits"]:
        if unit["status"] == "unassigned":
            assert f"heading {unit['headingLine']}," in markdown


def test_read_only_cli_is_deterministic():
    cmd = [sys.executable, str(Path(__file__).with_name("align_legge.py")), "--format", "json"]
    first = subprocess.check_output(cmd)
    assert first == subprocess.check_output(cmd)
    assert len(json.loads(first)["passages"]) == 489
