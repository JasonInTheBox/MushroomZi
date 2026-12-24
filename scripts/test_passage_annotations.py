"""Draft integrity, source identity and offline-only evaluation."""
import json

import pytest

from benchmark_annotations import cases, metrics, pilot_retriever, variants
from passage_annotations import PILOT, load_pilot
from search_analects import BOOKS_DIR, build_records


def test_dialogue_preserves_inferred_replies_and_source_order():
    rows = {row.passage_id: row for row in load_pilot().passages}
    assert all(row.focus for row in rows.values())
    assert rows["analects.05.10"].focus.subject == "zai-yu"
    assert "宰予晝寢" in rows["analects.05.10"].focus.evidence
    turns = rows["analects.12.07"].turns
    assert [t.speaker for t in turns] == ["zigong", "confucius"] * 3
    assert [t.text for t in turns if t.attribution == "contextual"] == [
        "曰。去兵。", "曰。去食。自古皆有死。民無信不立。",
    ]
    assert rows["analects.19.21"].turns[0].speaker == "zigong"
    report, reply = rows["analects.12.22"].turns[-2:]
    assert report.speaker == "fan-chi" and report.text.endswith("何謂也")
    assert report.attribution == "reported" and report.reported_speaker == "confucius"
    assert reply.speaker == "zixia" and reply.text.startswith("子夏曰。富哉")


@pytest.mark.parametrize("mutation", [
    "hash", "overlap", "unknown", "alias", "speaker", "inference", "duplicate", "approval", "self",
    "subject", "evidence", "reported", "case_alias", "duplicate_evidence", "embedded_quote",
])
def test_reject_broken_annotations(tmp_path, mutation):
    data = json.loads(PILOT.read_bytes())
    row = next(p for p in data["passages"] if p["passageId"] == "analects.12.07")
    turns = row["turns"]
    if mutation == "embedded_quote":
        turns[0]["embeddedQuote"] = "如切如磋"
    elif mutation == "case_alias":
        data["people"]["zilu"].append("ZIGONG")
    elif mutation == "duplicate_evidence":
        row["focus"]["evidence"].append(row["focus"]["evidence"][0])
    elif mutation == "subject":
        row["focus"]["subject"] = "yan-hui"
    elif mutation == "evidence":
        row["focus"]["evidence"] = ["宰予晝寢"]
    elif mutation == "reported":
        turns[0]["attribution"] = "reported"
    elif mutation == "hash":
        row["originalSha256"] = "0" * 64
    elif mutation == "overlap":
        turns.insert(1, turns[0])
    elif mutation == "unknown":
        turns[0]["addressee"] = "nobody"
    elif mutation == "alias":
        data["people"]["zigong"].append("子")
    elif mutation == "speaker":
        turns[0]["speaker"] = "confucius"
    elif mutation == "inference":
        turns[3]["attribution"] = "explicit"
    elif mutation == "duplicate":
        data["passages"].append(row)
    elif mutation == "approval":
        row["reviewStatus"] = "approved"
        row.pop("reviewedBy", None)
    else:
        row["related"].append(row["passageId"])
    path = tmp_path / "broken.json"
    path.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(ValueError):
        load_pilot(path)


@pytest.mark.parametrize("pid,index,change", [
    ("analects.02.05", 2, {"reportedSpeaker": "fan-chi"}),
    ("analects.02.21", 0, {"speaker": "zigong"}),
])
def test_reject_invented_book_two_speakers(tmp_path, pid, index, change):
    data = json.loads(PILOT.read_bytes())
    row = next(p for p in data["passages"] if p["passageId"] == pid)
    row["turns"][index].update(change)
    path = tmp_path / "wrong-speaker.json"
    path.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(ValueError, match=pid):
        load_pilot(path)


def test_variants_keep_source_records_and_evaluation_questions_separate():
    pilot = load_pilot()
    base = build_records(BOOKS_DIR, publishable_only=True)
    assert not any(record.field.startswith("draft.") for record in base)
    queries = {query.casefold().strip() for _, _, query, _, _ in cases()}
    for extra_path in ("evaluations/grounding-pairs.json", "scripts/fixtures/semantic-search-challenge.json"):
        path = BOOKS_DIR.parents[2] / extra_path
        if path.exists():
            data = json.loads(path.read_bytes())
            items = data if isinstance(data, list) else data.get("queries", [])
            for item in items:
                text = item.get("question") or item.get("query") or ""
                if text.strip():
                    queries.add(text.casefold().strip())
    assert all(question.casefold().strip() not in queries for row in pilot.passages
               for question in (row.question.en, row.question.zh))
    previous = base
    for i, (_, records) in enumerate(variants(base, pilot)):
        assert records[:len(previous)] == previous
        assert len(records) == len(base) + i * len(pilot.passages)
        assert all(r.field.startswith("draft.") for r in records[len(base):])
        previous = records
    with pytest.raises(ValueError, match="ineligible"):
        list(variants((), pilot))


def test_metrics_count_missing_targets_as_zero():
    assert metrics([1, 2, 5, None]) == {"hit@1": 1, "hit@3": 2, "hit@5": 3, "queries": 4, "mrr": 0.425}


def test_pilot_indexes_subject_and_event_but_returns_only_ids():
    pilot = load_pilot()
    row = next(r for r in pilot.passages if r.passage_id == "analects.05.10")

    def dense(texts):
        return lambda query: [float(row.focus.event.zh in t and "Zai Yu" in t) for t in texts]

    assert pilot_retriever(pilot, dense, depth=1)("xyzzy") == [row.passage_id]


def test_answer_retriever_returns_only_source_ids_when_draft_wins():
    pilot = load_pilot()
    target = pilot.passages[1]

    def dense(texts):
        return lambda query: [float(target.question.en in text) for text in texts]

    hits = pilot_retriever(pilot, dense)("xyzzy")
    assert hits[0] == target.passage_id
    assert len(set(hits)) == 3
    assert pilot_retriever(pilot, dense, depth=1)("xyzzy") == hits[:1]
    assert all(pid.startswith("analects.") for pid in hits)
