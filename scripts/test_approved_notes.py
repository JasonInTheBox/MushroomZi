"""Offline checks for the approved-notes comparison. No model or index is loaded."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import benchmark_approved_notes
from passage_annotations import PILOT, load_pilot
from search_analects import BOOKS_DIR


def test_fresh_questions_avoid_passages_used_by_earlier_fixtures():
    rows = json.loads(Path("evaluations/approved-notes.json").read_bytes())
    known = {p["id"] for f in BOOKS_DIR.glob("book-*.json") for p in json.loads(f.read_bytes())["passages"]}
    fresh = {pid for row in rows for pid in row["relevantPassageIds"]}
    later = {"fresh", "book10", "plain"}
    earlier = {pid for suite, _, _, targets in benchmark_approved_notes.questions() if suite not in later
               for pid in targets}
    assert len({row["id"] for row in rows}) == len(rows) == 32
    assert fresh <= known and not fresh & earlier


@pytest.mark.parametrize("name, before", [
    ("translated-drafts", ["approved-answers"]), ("fewer-refusals", ["approved-answers", "translated-drafts"])])
def test_later_answer_questions_use_unseen_passages(name, before):
    from benchmark_approved_answers import written

    rows, earlier = list(written(name)), [row for file in before for row in written(file)]
    targets = [pid for row in rows for pid in row[4]]
    assert len({row[1] for row in rows}) == len(rows) == 184
    assert sum(row[0] == "unanswerable" for row in rows) == 24
    assert not set(targets) & {pid for row in earlier for pid in row[4]}


def test_follow_up_chats_are_bilingual_and_name_real_passages():
    rows = json.loads(Path("evaluations/follow-ups.json").read_bytes())
    known = {p["id"] for f in BOOKS_DIR.glob("book-*.json") for p in json.loads(f.read_bytes())["passages"]}
    assert len({row["id"] for row in rows}) == len(rows) == 44
    assert {row["firstPassageId"] for row in rows} | {pid for row in rows for pid in row["targets"]} <= known
    topics = [{row["id"][:-3] for row in rows if row["language"] == lang} for lang in ("en", "zh")]
    assert topics[0] == topics[1]
    # Only the unanswerable follow-ups expect a refusal.
    assert all(bool(row["targets"]) == (row["kind"] != "none") for row in rows)


def test_private_server_uses_the_notes_unless_turned_off(monkeypatch):
    mushroom_api = pytest.importorskip("mushroom_api")
    import retrieval_api

    monkeypatch.delenv("MUSHROOM_ZI_ANNOTATIONS_PATH", raising=False)
    monkeypatch.setattr(retrieval_api, "build_retriever", lambda annotations_path: annotations_path)
    monkeypatch.setattr(mushroom_api, "create_app", lambda retrieve, annotations_path: (retrieve, annotations_path))
    assert retrieval_api.create_app() == (PILOT, PILOT)
    assert retrieval_api.create_app("off") == (None, "off")


def test_draft_copy_loads_as_approved_and_leaves_the_source_alone(tmp_path):
    source, target = tmp_path / "source.json", tmp_path / "copy.json"
    data = json.loads(PILOT.read_bytes())
    for key in ("reviewedBy", "reviewedAt", "reviewNote", "approvedSha256"):
        data["passages"][0].pop(key, None)
    data["passages"][0]["reviewStatus"] = "draft"
    source.write_text(json.dumps(data), encoding="utf-8")
    before = source.read_bytes()
    benchmark_approved_notes.approve_drafts(source, target)
    assert load_pilot(target).passages[0].review_status == "approved"
    assert source.read_bytes() == before


def test_compare_ranks_the_first_relevant_passage(monkeypatch):
    monkeypatch.setattr(benchmark_approved_notes, "group_candidates",
                        lambda pool, limit: [SimpleNamespace(passage_id=pid) for pid in pool[:limit]])
    rankers = {"without": lambda _: ["a", "b", "c"], "with": lambda _: []}
    row, = benchmark_approved_notes.compare(rankers, [("fresh", "q", "Q", ["c", "b"])])
    assert (row["without"], row["with"]) == (2, None)
    assert row["withoutTop"] == ["a", "b", "c"]


def test_answer_outcomes_need_the_right_passage_and_clause():
    from benchmark_approved_answers import outcome, summarize

    answered = {"status": "answered", "citations": [{"passageId": "a", "quote": "患不知人也"}]}
    refused = {"status": "insufficient_evidence", "citations": []}
    assert outcome(answered, ["a"], "不知人") == "right"
    assert outcome(answered, ["a"], "其他") == outcome(answered, ["b"], None) == "wrong"
    # Any answer to an unanswerable question is wrong.
    assert outcome(answered, [], None) == "wrong" and outcome(refused, [], None) == "refused"
    row = {"suite": "s", "without": {"outcome": "refused", "seconds": 1}, "with": {"outcome": "right", "seconds": 3}}
    line, = summarize([row])
    assert line["without"]["refused"] == line["with"]["right"] == 1 and line["with"]["wrong"] == 0
