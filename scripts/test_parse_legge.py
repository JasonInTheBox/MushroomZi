import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from parse_legge import SOURCE_PATH, parse_legge


SAMPLE = """Gutenberg header
*** START OF THE PROJECT GUTENBERG EBOOK SAMPLE ***
學而第一
BOOK I. HSIO R.
【第一章】【一節】甲文未完
  CHAPTER I. 1. The first sentence
接上文。
【第二章】乙文。
ends here.
  CHAP II. The second sentence.
【第三章】丙文。
  CHAP. II. Another printed II.
【第四章】丁文。
  CHAP. IV A heading with no final period.
[1.5]
*** END OF THE PROJECT GUTENBERG EBOOK SAMPLE ***
License text.
""".encode()


def test_languages_keep_independent_continuations_and_source_lines():
    result = parse_legge(SAMPLE)
    first_english = next(unit for unit in result.units if unit.language == "en")
    first_chinese = result.units[0]
    assert first_english.text == "1. The first sentence\nends here."
    assert [(span.start, span.end) for span in first_english.line_ranges] == [(6, 6), (9, 9)]
    assert first_chinese.text == "【一節】甲文未完\n接上文。"
    assert result.books[0].chinese_title == "學而第一"
    assert result.snapshot_sha256 == hashlib.sha256(SAMPLE).hexdigest()
    assert result == parse_legge(SAMPLE)


def test_punctuation_and_duplicate_headings_keep_printed_identity():
    result = parse_legge(SAMPLE)
    english = [unit for unit in result.units if unit.language == "en"]
    assert [(unit.printed_label, unit.occurrence) for unit in english] == [
        ("I", 1), ("II", 1), ("II", 2), ("IV", 1)
    ]
    assert {(issue.code, issue.line) for issue in result.diagnostics} >= {
        ("duplicate_chapter_label", 12), ("unclassified_line", 15),
    }


@pytest.mark.parametrize("raw, error", [
    (b"\xff", UnicodeDecodeError),
    (SAMPLE.split(b"*** END")[0], ValueError),
])
def test_malformed_input_fails(raw, error):
    with pytest.raises(error):
        parse_legge(raw)


def test_full_snapshot_coverage_and_known_anomalies():
    raw = SOURCE_PATH.read_bytes()
    result = parse_legge(raw)
    assert result.snapshot_sha256 == "e92780d776ce096aac09e8416a70e1d421d3074de9e35c852c0565b456e42d30"
    assert result.line_count == 4876
    assert [book.number for book in result.books] == list(range(1, 21))
    chinese = [unit for unit in result.units if unit.language == "zh-Hant"]
    english = [unit for unit in result.units if unit.language == "en"]
    assert len(chinese) == 493
    assert len(english) == 499

    text_lines = [
        line for unit in result.units for span in unit.line_ranges
        for line in range(span.start, span.end + 1)
    ]
    excluded_lines = [
        line for item in result.excluded for line in range(item.lines.start, item.lines.end + 1)
    ]
    assert sorted(text_lines + excluded_lines) == list(range(1, 4877))

    english_1_2 = next(unit for unit in english if unit.book_number == 1 and unit.printed_label == "II")
    assert [(span.start, span.end) for span in english_1_2.line_ranges] == [(105, 110), (116, 118)]
    assert "That being established" in english_1_2.text
    english_14_30 = next(unit for unit in english if unit.book_number == 14 and unit.printed_label == "XXX")
    assert [(span.start, span.end) for span in english_14_30.line_ranges] == [(3120, 3124)]
    mismatches = {issue.book_number for issue in result.diagnostics if issue.code == "language_count_mismatch"}
    assert mismatches == {3, 5, 7, 8, 12, 13}
    assert any(issue.code == "chapter_label_gap" and issue.line == 507 for issue in result.diagnostics)
    assert any(issue.code == "possible_missing_chapter_marker" and issue.line == 494 for issue in result.diagnostics)


def test_cli_outputs_json_without_writing_source(tmp_path):
    source = tmp_path / "source.txt"
    source.write_bytes(SAMPLE)
    script = Path(__file__).with_name("parse_legge.py")
    process = subprocess.run(
        [sys.executable, str(script), "--source", str(source)], capture_output=True, check=True
    )
    assert len(json.loads(process.stdout)["units"]) == 8
    assert source.read_bytes() == SAMPLE
    assert list(tmp_path.iterdir()) == [source]
