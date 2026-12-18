import json
from io import StringIO

import pytest

import benchmark_inference as runner
from benchmark_inference import evaluate, load_cases, read_stream


def test_open_questions_use_fresh_sources_and_control_language_only():
    old = {key for case in load_cases() for key in case["texts"]}
    cases = load_cases(runner.OPEN_FIXTURE)
    assert len({c["id"] for c in cases}) == 12
    for lang in ("en", "zh"):
        group = [c for c in cases if c["language"] == lang]
        assert len(group) == 6
        assert sum(c["answer"] == "unknown" for c in group) == 2
    for case in cases:
        assert len(case["texts"]) == 2 and old.isdisjoint(case["texts"])
        if case["answer"] == "supported":
            assert case["support"] in case["texts"][case["citation"]]
        implicit = runner.prompt(case, "implicit")
        explicit = runner.prompt(case, "explicit")
        label = "English" if case["language"] == "en" else "modern Chinese"
        assert explicit == implicit.replace("the language of the question", label)
        assert implicit != explicit and case["question"] in explicit
        assert runner.prompt(dict(case, answer="hidden", citation="hidden", support="hidden"), "explicit") == explicit


def test_open_answer_needs_the_correct_source_and_supporting_clause():
    case = load_cases(runner.OPEN_FIXTURE)[0]
    data = dict(answer="supported", explanation="A modern application.", citation=case["citation"], quote=case["support"])
    assert evaluate(case, json.dumps(data))["passed"]
    for change in ({"explanation": " "}, {"quote": case["support"] + "made up"}, {"citation": "0.0"}):
        assert not evaluate(case, json.dumps(data | change))["passed"]


def test_reversing_evidence_changes_only_display_order():
    forward = load_cases(runner.OPEN_FIXTURE)
    backward = load_cases(runner.OPEN_FIXTURE, reverse=True)
    for a, b in zip(forward, backward, strict=True):
        assert a == b
        assert list(a["texts"]) == list(reversed(b["texts"]))
        assert runner.prompt(a, "explicit") != runner.prompt(b, "explicit")


def test_cases_are_balanced_and_grounded():
    cases = load_cases()
    assert len({case["id"] for case in cases}) == 12
    for language in ("en", "zh"):
        group = [case for case in cases if case["language"] == language]
        assert len(group) == 6
        assert sum(case["answer"] == "unknown" for case in group) == 2
        for case in group:
            assert len(case["texts"]) == 2
            if case["answer"] != "unknown":
                assert case["support"] in case["texts"][case["citation"]]


def test_wrong_source_invented_quote_and_empty_output_fail():
    case = next(c for c in load_cases() if c["answer"] != "unknown")
    response = dict(answer=case["answer"], citation=case["citation"], quote=case["support"], explanation="Example")
    assert evaluate(case, json.dumps(response))["passed"]
    for change in ({"citation": "9.99"}, {"quote": "invented"}, {"quote": ""}, {"answer": "unknown"}):
        assert not evaluate(case, json.dumps(response | change))["passed"]
    for invalid in ("", "[]", "{}", "null", "text"):
        assert not evaluate(case, invalid)["passed"]


def test_abstention_requires_empty_evidence():
    case = next(c for c in load_cases() if c["answer"] == "unknown")
    response = dict(answer="unknown", citation="", quote="", explanation="No evidence.")
    assert evaluate(case, json.dumps(response))["passed"]
    assert not evaluate(case, json.dumps(response | {"citation": "1.1"}))["passed"]


def test_stream_rejects_incomplete_generation():
    for events in ([], [{"response": "half"}], [{"error": "failed"}]):
        with pytest.raises(RuntimeError):
            read_stream(map(json.dumps, events), 0)


def test_stream_records_truncation_and_decode_speed():
    events = [{"response": "part"}, {"response": "ial", "done": True, "done_reason": "length",
                                     "eval_count": 20, "eval_duration": 500000000, "load_duration": 0}]
    result = read_stream(map(json.dumps, events), 0)
    assert result["truncated"] and result["response"] == "partial"
    assert result["tokens_s"] == 40


def test_interrupted_request_unloads_only_the_test_model(monkeypatch):
    calls = []
    model = {"name": "qwen3:8b", "digest": "test"}
    states = iter([[], [model], []])

    def fake_api(port, path, body=None):
        calls.append((path, body))
        if path == "tags":
            return StringIO(json.dumps({"models": [model]}))
        if path == "ps":
            return StringIO(json.dumps({"models": next(states)}))
        if body["keep_alive"] == 0:
            return StringIO("{}")
        if "ready" in body["prompt"]:
            return StringIO(json.dumps(dict(response="{}", done=True, done_reason="stop",
                                            eval_count=1, eval_duration=1, load_duration=1)))
        return StringIO('{"error":"disconnected"}')

    monkeypatch.setattr(runner, "api", fake_api)
    with pytest.raises(RuntimeError, match="disconnected"):
        runner.benchmark(model["name"], 21434, load_cases())
    assert calls[-2:] == [("generate", {"model": model["name"], "keep_alive": 0}), ("ps", None)]
