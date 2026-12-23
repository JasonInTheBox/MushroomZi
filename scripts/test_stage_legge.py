import json
from pathlib import Path
from unittest.mock import patch

import pytest

from align_legge import load_alignment_books
from parse_legge import SOURCE_PATH, parse_legge
from stage_legge import REVIEW_PATH, ReviewedMappings, stage_corpus, write_stage
from validate_corpus import BOOKS_DIR, load_json


@pytest.fixture(scope="module")
def inputs():
    books = load_alignment_books()
    parsed = parse_legge(SOURCE_PATH.read_bytes())
    return parsed, books


@pytest.fixture(scope="module")
def staged(inputs):
    return stage_corpus(*inputs, ReviewedMappings.model_validate(load_json(REVIEW_PATH)))


def test_only_reviewed_passages_change(staged, inputs):
    files = staged
    assert len(files) == 21
    changed = set()
    for book in inputs[1]:
        current = book.model_dump(exclude_unset=True)
        candidate = json.loads(files[f"book-{book.book.number:02}.json"])
        assert {k: v for k, v in candidate.items() if k != "passages"} == {
            k: v for k, v in current.items() if k != "passages"
        }
        by_id = {p["id"]: p for p in candidate["passages"]}
        changed.update(by_id.keys() - {p["id"] for p in current["passages"]})
        for original in current["passages"]:
            replacement = by_id[original["id"]]
            if original["translations"] != replacement["translations"]:
                changed.add(original["id"])
            allowed = {"translations"}
            if original["id"] in ("analects.14.37", "analects.14.38"):
                allowed.add("original")
            assert {k: v for k, v in original.items() if k not in allowed} == {
                k: v for k, v in replacement.items() if k not in allowed}
    expected = {mapping["passageId"] for mapping in load_json(REVIEW_PATH)["mappings"]}
    assert changed == expected
    manifest = json.loads(files["manifest.json"])
    assert manifest["reviewedCount"] == len(expected)
    pending = [passage_id for group in manifest["pendingGroups"] for passage_id in group["passageIds"]]
    all_ids = {p["id"] for name, data in files.items() if name.startswith("book-")
               for p in json.loads(data)["passages"]}
    unresolved = {entry["passageId"] for entry in manifest["unresolved"]}
    assert set(pending) == all_ids - expected - unresolved
    assert len(all_ids) == len(expected) + len(unresolved) + len(pending)
    assert len(pending) == len(set(pending))


def test_full_review_covers_both_languages_and_splits_the_duplicate(staged):
    manifest = json.loads(staged["manifest.json"])
    assert manifest["reviewedCount"] == 502
    assert manifest["pendingGroups"] == []
    assert manifest["unresolved"] == []
    assert {int(row["passageId"].split(".")[1]) for row in manifest["mappings"]} == set(range(1, 21))
    assert manifest["unassignedEnglish"] == []
    assert manifest["unassignedChinese"] == []
    passages = {row["id"]: row for row in json.loads(staged["book-14.json"])["passages"]}
    ids = list(passages)
    i = ids.index("analects.14.46")
    assert ids[i-1:i+2] == ["analects.14.11", "analects.14.46", "analects.14.12"]
    assert passages["analects.14.37"]["original"]["text"].endswith("其次辟言。")
    assert passages["analects.14.38"]["original"]["text"] == "子曰、作者七人矣。"
    assert "seven men" not in passages["analects.14.37"]["translations"][0]["text"]
    assert "seven men" in passages["analects.14.38"]["translations"][0]["text"]


def test_restored_passages_cannot_overwrite_an_existing_id(inputs):
    plan = load_json(REVIEW_PATH)
    plan["mappings"][0]["insertAfter"] = 2
    with pytest.raises(ValueError, match="invalid insertion"):
        stage_corpus(*inputs, ReviewedMappings.model_validate(plan))


def without_generated_commentary(book):
    # The pinned cutover protects source material; generated commentary keeps growing after it.
    for passage in book["passages"]:
        passage["commentary"] = [item for item in passage["commentary"]
                                 if item["kind"] == "scholarly_interpretation"]
    return book


def test_active_books_match_the_reviewed_local_cutover(staged):
    for path in sorted(BOOKS_DIR.glob("book-*.json")):
        assert without_generated_commentary(load_json(path)) == without_generated_commentary(
            json.loads(staged[path.name])), path.name


def test_book_one_stages_the_reviewed_direct_candidates_and_keeps_continuations(staged):
    passages = json.loads(staged["book-01.json"])["passages"]
    translations = {
        passage["number"]: item["text"]
        for passage in passages for item in passage["translations"] if item["translator"] == "James Legge"
    }
    assert {1, 2, 3, 4, 5, 7, 8, 10, 11, 12, 13, 16} <= translations.keys()
    assert "That being established" in translations[2]
    assert translations[2].count("\n\n") == 1
    assert "if, in serving his prince" in translations[7]
    assert "I will certainly say that he has." in translations[7]
    assert translations[8].count("\n\n") == 3

    manifest = json.loads(staged["manifest.json"])
    by_id = {row["passageId"]: row for row in manifest["mappings"]}
    for passage, ranges in [(2, [(105, 110), (116, 118)]), (7, [(142, 145), (151, 154)])]:
        reference = by_id[f"analects.01.{passage:02}"]["english"][0]
        assert reference["lineRanges"] == [{"start": start, "end": end} for start, end in ranges]


def test_book_two_stages_reviewed_direct_candidates_without_normalizing_subsections(staged):
    passages = json.loads(staged["book-02.json"])["passages"]
    translations = {
        passage["number"]: item["text"]
        for passage in passages for item in passage["translations"] if item["translator"] == "James Legge"
    }
    assert {2, 3, 4, 6, 7, 8, 10, 11, 12, 14, 15, 16, 17, 18, 21, 22, 23, 24} <= translations.keys()
    assert len(translations[4].split("\n\n")) == 6
    assert translations[10].lower().count("how can a man conceal his character?") == 2
    assert len(translations[10].split("\n\n")) == 5
    assert "This then also constitutes the exercise of government." in translations[21]

    manifest = json.loads(staged["manifest.json"])
    by_id = {row["passageId"]: row for row in manifest["mappings"]}
    for passage, ranges in [(4, [(260, 264), (270, 273)]), (21, [(377, 378), (385, 389)])]:
        reference = by_id[f"analects.02.{passage:02}"]["english"][0]
        assert reference["lineRanges"] == [{"start": start, "end": end} for start, end in ranges]


def test_staged_translation_retains_printed_occurrences_and_multiple_spans(staged):
    book14 = json.loads(staged["book-14.json"])
    rows = {row["id"]: row for row in book14["passages"]}
    assert rows["analects.14.28"]["translations"][0]["id"] == "analects.14.28.en.legge-gutenberg-4094"
    assert "Book XIV, Chapter XXX" in rows["analects.14.28"]["translations"][0]["source"]["citation"]
    assert "Tsang said" in rows["analects.14.26"]["translations"][0]["text"]
    assert "\n\n" in rows["analects.14.26"]["translations"][0]["text"]
    manifest = json.loads(staged["manifest.json"])
    mappings = {row["passageId"]: row for row in manifest["mappings"]}
    assert [reference["lineRanges"] for reference in mappings["analects.14.26"]["english"]] == [
        [{"start": 3113, "end": 3115}], [{"start": 3116, "end": 3117}],
    ]
    assert "occurrence 1" in mappings["analects.02.17"]["english"][0]["locator"]
    assert "occurrence 2" in mappings["analects.02.18"]["english"][0]["locator"]


def test_one_printed_chapter_can_be_shared_at_a_reviewed_text_boundary(inputs):
    source, _ = inputs
    units = {unit.heading_line: unit for unit in source.units}
    chinese_split = units[3264].text.index("明日遂行")
    english_split = units[3267].text.index("On this, he")
    plan = load_json(REVIEW_PATH)
    plan["mappings"] = [
        {
            "passageId": "analects.15.01", "chineseHeadings": [3264], "englishHeadings": [3267],
            "chineseSlices": [{"headingLine": 3264, "start": 0, "end": chinese_split}],
            "englishSlices": [{"headingLine": 3267, "start": 0, "end": english_split}],
            "reason": "The first passage ends after the reply about military affairs.",
        },
        {
            "passageId": "analects.15.02", "chineseHeadings": [3264], "englishHeadings": [3267],
            "chineseSlices": [{"headingLine": 3264, "start": chinese_split, "end": len(units[3264].text)}],
            "englishSlices": [{"headingLine": 3267, "start": english_split, "end": len(units[3267].text)}],
            "reason": "The second passage starts with the departure and includes the hardship in Chan.",
        },
    ]
    stage = stage_corpus(*inputs, ReviewedMappings.model_validate(plan))
    first, second = json.loads(stage["book-15.json"])["passages"][:2]
    assert first["translations"][0]["text"].endswith("military matters.'")
    assert second["translations"][0]["text"].startswith("On this, he took his departure the next day.")
    manifest = json.loads(stage["manifest.json"])
    refs = [mapping["english"][0] for mapping in manifest["mappings"]]
    assert refs[0]["characterOffsets"]["end"] <= refs[1]["characterOffsets"]["start"]
    assert refs[0]["lineRanges"] == [{"start": 3267, "end": 3269}]
    assert refs[1]["lineRanges"] == [{"start": 3269, "end": 3276}]
    assert 3267 not in {item["headingLine"] for item in manifest["unassignedEnglish"]}

    plan["mappings"][1]["englishSlices"][0]["start"] = english_split - 2
    with pytest.raises(ValueError, match="overlap"):
        stage_corpus(*inputs, ReviewedMappings.model_validate(plan))
    plan["mappings"][1]["englishSlices"][0]["end"] = len(units[3267].text) + 1
    with pytest.raises(ValueError, match="invalid character offsets"):
        stage_corpus(*inputs, ReviewedMappings.model_validate(plan))


def test_reviewed_staging_repairs_wrap_at_an_existing_source_hyphen(inputs):
    plan = load_json(REVIEW_PATH)
    plan["mappings"] = [row for row in plan["mappings"] if row["passageId"] == "analects.17.06"] + [{
        "passageId": "analects.20.01", "chineseHeadings": [4424],
        "englishHeadings": [4428], "reason": "All nine sections match the canonical passage.",
    }]
    plan["unresolved"] = []
    stage = stage_corpus(*inputs, ReviewedMappings.model_validate(plan))
    text = json.loads(stage["book-20.json"])["passages"][0]["translations"][0]["text"]
    assert "Heaven-determined" in text
    assert "dark-coloured" in text
    assert len(text.split("\n\n")) == 9
    punctuation = json.loads(stage["book-17.json"])["passages"][5]["translations"][0]["text"]
    assert "learning;-- the beclouding here leads to rudeness" in punctuation


@pytest.mark.parametrize("change, error", [
    ("source hash", "source digest"),
    ("corpus hash", "corpus digest"),
    ("reuse heading", "reuse source heading"),
    ("wrong language", "English heading"),
    ("wrong book", "English heading"),
])
def test_staging_rejects_stale_inputs_and_bad_decisions(inputs, change, error):
    plan = load_json(REVIEW_PATH)
    if change == "source hash":
        plan["source"]["snapshotSha256"] = "0" * 64
    elif change == "corpus hash":
        plan["corpusSha256"] = "0" * 64
    elif change == "reuse heading":
        second_xvii = next(row for row in plan["mappings"] if row["passageId"] == "analects.02.18")
        second_xvii["englishHeadings"] = [344]
    elif change == "wrong language":
        plan["mappings"][0]["englishHeadings"] = [93]
    else:
        plan["mappings"][0]["englishHeadings"] = [344]
    with pytest.raises(ValueError, match=error):
        stage_corpus(*inputs, ReviewedMappings.model_validate(plan))


def test_stage_write_is_repeatable_and_does_not_overwrite(staged, tmp_path):
    output = tmp_path / "stage"
    assert write_stage(output, staged)
    assert not write_stage(output, staged)
    manifest = output / "manifest.json"
    manifest.write_bytes(b"local edit")
    with pytest.raises(ValueError, match="already exists"):
        write_stage(output, staged)
    assert manifest.read_bytes() == b"local edit"
    with pytest.raises(ValueError, match="outside content"):
        write_stage(BOOKS_DIR, staged)


def test_failed_staging_write_never_publishes_a_partial_preview(staged, tmp_path):
    output = tmp_path / "stage"
    write_bytes = Path.write_bytes

    def fail_at_manifest(path, data):
        if path.name == "manifest.json":
            raise OSError("disk full")
        return write_bytes(path, data)

    with patch.object(Path, "write_bytes", fail_at_manifest):
        with pytest.raises(OSError, match="disk full"):
            write_stage(output, staged)
    assert list(tmp_path.iterdir()) == []
