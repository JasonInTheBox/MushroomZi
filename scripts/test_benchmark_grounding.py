"""Tests for the fresh bilingual grounding pairs fixture and FA/FR scoring."""
import json
import re
from pathlib import Path

import pytest


PAIRS_PATH = Path("evaluations/grounding-pairs.json")
MATCHED_PATH = Path("evaluations/grounding-matched.json")
OPEN_PATH = Path("evaluations/open-inference.json")
BOOKS_DIR = Path("content/books/analects")


def load_originals():
    originals = {}
    for path in sorted(BOOKS_DIR.glob("book-*.json")):
        for passage in json.loads(path.read_bytes())["passages"]:
            originals[passage["id"]] = passage["original"]["text"]
    return originals


@pytest.mark.parametrize("path", [PAIRS_PATH, MATCHED_PATH, Path("evaluations/exchanges.json")])
def test_grounding_pairs_are_valid_bilingual_and_disjoint_from_dev_fixture(path):
    originals = load_originals()
    pairs = json.loads(path.read_bytes())
    open_cases = json.loads(OPEN_PATH.read_bytes())

    dev_ids = {
        "analects." + ".".join(part.zfill(2) for part in src.split("."))
        for row in open_cases
        for src in row["sources"]
    }
    languages = {pair["language"] for pair in pairs}
    assert languages == {"en", "zh"}
    assert len(pairs) >= 6

    seen_ids = set()
    for pair in pairs:
        assert pair["id"] not in seen_ids
        seen_ids.add(pair["id"])
        assert pair["direct"]["passageId"] != pair["related"]["passageId"]
        for role in ("direct", "related"):
            item = pair[role]
            pid = item["passageId"]
            assert pid in originals, f"Unknown passage ID {pid}"
            assert pid not in dev_ids, f"Held-out passage {pid} overlaps open-inference.json"
            assert len(re.findall(r"[一-鿿]", item["quote"])) >= 2
            assert item["quote"] in originals[pid], f"Quote not verbatim in {pid}"
            assert item["explanation"].strip()


def test_matched_languages_share_evidence_and_exclude_prior_passages():
    prior = {pair[role]["passageId"] for pair in json.loads(PAIRS_PATH.read_bytes())
             for role in ("direct", "related")}
    topics = {}
    for row in json.loads(MATCHED_PATH.read_bytes()):
        topic, lang = row["id"].rsplit("-", 1)
        assert lang == row["language"]
        assert row["question"].strip()
        evidence = [(row[role]["passageId"], row[role]["quote"]) for role in ("direct", "related")]
        assert not any(pid in prior for pid, _ in evidence)
        topics.setdefault(topic, {})[lang] = evidence
    assert len(topics) >= 6
    for translations in topics.values():
        assert translations["en"] == translations["zh"]


def test_score_grounding_pairs_tracks_false_acceptances_and_rejections_separately(monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    _ = fastapi
    from fastapi.testclient import TestClient
    from mushroom_api import create_app
    from benchmark_grounding import score_grounding_pairs

    token = "b" * 48
    monkeypatch.setenv("MUSHROOM_ZI_API_TOKEN", token)
    app = create_app()
    pairs = json.loads(PAIRS_PATH.read_bytes())[:2]

    # Simulate a reviewer that accepts pair 0 direct (TP), rejects pair 1 direct (FR),
    # accepts pair 0 related (FA), and rejects pair 1 related (TN).
    verdicts = iter([
        {"sourceSpeaker": "子", "answerSpeaker": "孔子", "requiredTopic": "a", "passageTopic": "a",
         "relevant": True, "claimsSupported": True, "attributionCorrect": True},
        {"sourceSpeaker": "子", "answerSpeaker": "孔子", "requiredTopic": "a", "passageTopic": "a",
         "relevant": True, "claimsSupported": True, "attributionCorrect": True},
        {"sourceSpeaker": "子", "answerSpeaker": "孔子", "requiredTopic": "b", "passageTopic": "b",
         "relevant": False, "claimsSupported": True, "attributionCorrect": True},
        {"sourceSpeaker": "子", "answerSpeaker": "孔子", "requiredTopic": "b", "passageTopic": "c",
         "relevant": False, "claimsSupported": True, "attributionCorrect": True},
    ])
    reviews = []

    def stub_review(*args):
        v = next(verdicts)
        reviews.append((v, 0.01))
        return v

    app.state.review = stub_review
    app.state.only_describes = lambda *_: False
    monkeypatch.setattr("mushroom_api.inference.invents_detail", lambda *_: False)
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        result = score_grounding_pairs(client, pairs, reviews)

    assert result["totalPairs"] == 2
    assert result["directAccepted"] == 1
    assert result["falseRejections"] == 1
    assert result["relatedRejected"] == 1
    assert result["falseAcceptances"] == 1
    assert len(result["details"]) == 4
    assert result["invalidReviews"] == 0
    assert result["byLanguage"]["en"] == {
        "directAccepted": 1, "falseRejections": 0, "relatedRejected": 0,
        "falseAcceptances": 1, "totalPairs": 1, "invalidReviews": 0,
    }
    assert result["byLanguage"]["zh"] == {
        "directAccepted": 0, "falseRejections": 1, "relatedRejected": 1,
        "falseAcceptances": 0, "totalPairs": 1, "invalidReviews": 0,
    }

    wrong = {"sourceSpeaker": "子", "answerSpeaker": "曾子", "requiredTopic": "a", "passageTopic": "a",
             "relevant": True, "claimsSupported": True, "attributionCorrect": True}
    verdicts = iter([wrong, wrong])
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        rejected = score_grounding_pairs(client, pairs[:1], reviews)
    assert all(row["speakerRejected"] for row in rejected["details"])

    # A malformed verdict withholds both drafts. Report that separately from API outcomes.
    verdicts = iter([{}, {}])
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        invalid = score_grounding_pairs(client, pairs[:1], reviews)
    assert invalid["invalidReviews"] == 2
    assert invalid["falseRejections"] == invalid["relatedRejected"] == 1
    assert not any(row["validReview"] or row["speakerRejected"] for row in invalid["details"])
