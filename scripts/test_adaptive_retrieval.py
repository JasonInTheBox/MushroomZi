"""Offline policy checks with no model or network dependencies."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from answer_evaluation import answer_matches
from benchmark_adaptive_retrieval import adaptive, compare, summarize


def test_expand_once_on_refusal_without_using_reference_labels():
    refusal = {"status": "insufficient_evidence"}
    wrong = {"status": "answered", "passageId": "analects.04.15"}
    calls = []

    def wider():
        calls.append(3)
        return refusal

    assert adaptive(wrong, wider) is wrong
    assert not calls
    assert adaptive(refusal, wider) is refusal
    assert calls == [3]


def test_never_retry_unavailability():
    with pytest.raises(ValueError):
        adaptive({"status": "model_unavailable"}, lambda: pytest.fail("unexpected retry"))


def test_score_requires_both_source_and_clause():
    case = {"citation": "1.16", "support": "患不知人也"}
    answer = {"status": "answered", "passageId": "analects.01.16", "quote": "患不知人也"}
    assert answer_matches(case, answer)
    assert not answer_matches(case, answer | {"passageId": "analects.04.14"})
    assert not answer_matches(case, answer | {"quote": "子曰"})
    assert not answer_matches({}, answer)
    assert answer_matches({}, {"status": "insufficient_evidence"})


def test_new_questions_are_balanced_and_support_is_exact():
    from benchmark_annotations import cases, original_pilot
    from passage_annotations import load_pilot
    from search_analects import BOOKS_DIR

    rows = json.loads(Path("evaluations/adaptive-retrieval.json").read_bytes())
    existing = {query.strip().casefold() for _, _, query, _, _ in cases()}
    pilot = load_pilot()
    original_ids = {p.passage_id for p in original_pilot(pilot).passages}
    existing.update(q.casefold() for p in pilot.passages for q in (p.question.en, p.question.zh))
    originals = {p["id"]: p["original"]["text"] for f in BOOKS_DIR.glob("book-*.json")
                 for p in json.loads(f.read_bytes())["passages"]}
    assert len({case["id"] for case in rows}) == len(rows) == 8
    for lang in ("en", "zh"):
        group = [case for case in rows if case["language"] == lang]
        assert len(group) == 4 and sum("citation" in case for case in group) == 2
    for case in rows:
        assert case["question"].strip().casefold() not in existing
        if "citation" in case:
            pid = "analects." + ".".join(x.zfill(2) for x in case["citation"].split("."))
            assert pid not in original_ids
            assert case["support"] and case["support"] in originals[pid]


def test_pair_comparison_prices_fallback_and_exposes_false_acceptance():
    state = SimpleNamespace()
    seen = []

    def post(path, json):
        assert path == "/v1/answers" and set(json) == {"question", "locale"}
        seen.append(state.shortlist)
        if len(state.shortlist) == 1:
            result = {"status": "insufficient_evidence", "citations": []}
        else:
            result = {"status": "answered", "citations": [{"passageId": "analects.01.16", "quote": "患不知人也"}]}
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: result)

    client = SimpleNamespace(app=SimpleNamespace(state=state), post=post)
    example = {"id": "one", "language": "en", "question": "Q"}
    ids = ["analects.01.01", "analects.01.16", "analects.02.02"]
    rows = compare(client, lambda _: ids, [example | {"citation": "1.16", "support": "患不知人也"},
                                          example | {"id": "two"}])
    assert seen == [ids[:1], ids] * 2
    assert rows[0]["adaptive"]["passed"] and not rows[1]["adaptive"]["passed"]
    summary = summarize(rows)
    assert summary["adaptive"]["falseAcceptances"] == 1
    assert summary["adaptive"]["attempts"] == 4
    assert summary["three"]["attempts"] == 2
    missing = compare(client, lambda _: ids, [example | {"citation": "1.16", "support": "不患人之不己知"}])
    assert summarize(missing)["three"]["wrongCitations"] == 0
    assert summarize(missing)["three"]["missingSupport"] == 1
