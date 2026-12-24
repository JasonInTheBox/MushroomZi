"""Tests for Phase 9A.5 502-passage scaffolding and Phase 9A.6 approved-only assistant integration."""
import json

import pytest

from passage_annotations import PILOT, content_sha256, load_pilot
from retrieval_api import approved_teaching_records, build_retriever
from scaffold_annotations import scaffold_corpus, extract_draft_turns
from search_analects import BOOKS_DIR, build_records
from source_evidence import parallel_turns, source_index


def test_book_one_has_bilingual_evidence_for_each_turn():
    pilot = load_pilot()
    aligned = parallel_turns(pilot)
    rows = {p.passage_id: p for p in pilot.passages if p.passage_id.startswith("analects.01.")}
    assert set(rows) == {pid for pid in source_index() if pid.startswith("analects.01.")}
    for pid, row in rows.items():
        assert row.teaching and row.focus and row.question and row.application
        assert len(row.themes) >= 2 and row.related
        assert len(aligned[pid]) == len(row.turns)
        assert all(turn.speaker != "unresolved" for turn in row.turns)
    inquiry = rows["analects.01.10"]
    assert inquiry.focus.subject == "confucius"
    assert "夫子" not in pilot.people["confucius"]
    assert inquiry.focus.subject_title == "夫子"
    assert inquiry.turns[0].text.endswith("抑與之與 。")
    assert inquiry.turns[1].text.startswith("子貢曰。夫子溫")
    assert [(t.speaker, t.addressee) for t in inquiry.turns] == [("ziqin", "zigong"), ("zigong", "ziqin")]
    poetry = rows["analects.01.15"].turns
    assert [t.speaker for t in poetry] == ["zigong", "confucius"] * 2
    assert "如切如磋" in poetry[2].text and "Book of Poetry" in aligned["analects.01.15"][2]["english"]


def test_book_two_preserves_self_report_anonymous_question_and_narration():
    pilot = load_pilot()
    aligned = parallel_turns(pilot)
    rows = {p.passage_id: p for p in pilot.passages if p.passage_id.startswith("analects.02.")}
    assert set(rows) == {pid for pid in source_index() if pid.startswith("analects.02.")}
    for pid, row in rows.items():
        assert row.teaching and row.focus and row.question and row.application
        assert len(row.themes) >= 2 and row.related
        assert len(aligned[pid]) == len(row.turns)
    turns = rows["analects.02.05"].turns
    assert [t.speaker for t in turns] == ["meng-yizi", "confucius", "confucius", "fan-chi", "confucius"]
    assert turns[1].addressee == "meng-yizi"
    assert turns[2].addressee == "fan-chi" and turns[2].reported_speaker == "confucius"
    assert "我對曰、無違" in turns[2].text and "I answered him" in aligned["analects.02.05"][2]["english"]
    assert rows["analects.02.09"].focus.subject == "yan-hui"
    assert rows["analects.02.17"].turns[0].addressee == "zilu"
    assert [t.speaker for t in rows["analects.02.18"].turns] == ["confucius"]
    assert rows["analects.02.21"].turns[0].speaker == "unnamed-questioner"
    assert aligned["analects.02.21"][0]["basis"] == "anonymous"


def test_book_three_distinguishes_dialogue_from_narration_and_quotations():
    pilot = load_pilot()
    aligned = parallel_turns(pilot)
    rows = {p.passage_id: p for p in pilot.passages if p.passage_id.startswith("analects.03.")}
    assert set(rows) == {pid for pid in source_index() if pid.startswith("analects.03.")}
    for pid, row in rows.items():
        assert row.teaching and row.focus and row.question and row.application
        assert len(row.themes) >= 2 and row.related
        assert len(aligned[pid]) == len(row.turns)
    assert rows["analects.03.06"].turns[1].speaker == "ran-you"
    followup = rows["analects.03.08"].turns[2]
    assert (followup.speaker, followup.attribution) == ("zixia", "contextual")
    assert "指其掌" not in rows["analects.03.11"].turns[-1].text
    assert rows["analects.03.12"].turns[0].text.startswith("子曰")
    assert [t.speaker for t in rows["analects.03.21"].turns] == ["duke-ai", "zai-wo", "confucius"]
    exchange = rows["analects.03.22"].turns
    assert [t.speaker for t in exchange] == ["confucius", "unnamed-questioner"] * 2 + ["confucius"]
    assert exchange[-1].attribution == "contextual" and aligned["analects.03.22"][-1]["basis"] == "named"
    warden = rows["analects.03.24"].turns
    assert [t.speaker for t in warden] == ["yi-warden", "yi-warden"]
    assert "從者見之" not in warden[0].text


def test_later_books_preserve_nested_speech_and_distinguish_listeners():
    pilot = load_pilot()
    rows = {r.passage_id: r for r in pilot.passages}
    aligned = parallel_turns(pilot)
    for pid in ("analects.17.03", "analects.17.07"):
        report, answer = rows[pid].turns[-2:]
        assert report.reported_speaker == "confucius" and "聞諸夫子曰" in report.text
        assert answer.speaker == "confucius"
    question, reply = rows["analects.19.22"].turns
    assert "問於子貢曰。仲尼焉學" in question.text and reply.text.startswith("子貢曰。文武")
    assert rows["analects.10.11"].turns[-1].attribution == "narration"
    assert rows["analects.16.13"].turns[1].embedded_quote == "學詩乎"
    for pid in ("analects.19.14", "analects.19.15"):
        # The Chinese 子游曰 decides, while the record keeps Legge's different name visible.
        assert (rows[pid].turns[0].speaker, rows[pid].turns[0].attribution) == ("ziyou", "explicit")
        assert aligned[pid][0]["basis"] == "conflict"
    rows["analects.19.14"].turns[0].attribution = "contextual"
    with pytest.raises(ValueError, match="19.14"):
        parallel_turns(pilot)
    assert aligned["analects.07.26"][0]["english"].startswith("The Master said")
    assert "A good man" in aligned["analects.07.26"][1]["english"]


def test_named_evidence_requires_a_matching_english_name():
    pilot = load_pilot()
    # Removing the English name leaves the original Chinese marker intact.
    pilot.people["zixia"] = ["子夏", "Zixia", "hsia"]
    with pytest.raises(ValueError, match="01.07"):
        parallel_turns(pilot)


def test_source_topics_and_answers_are_supported_in_the_full_dataset():
    rows = {r.passage_id: r for r in load_pilot().passages}
    index = source_index()
    assert rows.keys() == index.keys()
    for pid, row in rows.items():
        assert index[pid]["theme"] in row.themes, pid
    assert rows["analects.01.15"].turns[2].embedded_quote == "如切如磋、如琢如磨"
    assert "己所不欲、勿施於人" in rows["analects.12.02"].focus.evidence
    assert "analects.11.07" in rows["analects.06.03"].related
    assert "analects.06.03" in rows["analects.11.07"].related


def test_parallel_sources_distinguish_named_replies_from_context():
    pilot = load_pilot()
    evidence = parallel_turns(pilot)
    assert set(evidence) == {row.passage_id for row in pilot.passages}
    assert "said the Master" in evidence["analects.12.07"][3]["english"]
    assert evidence["analects.12.07"][5]["basis"] == "named"
    assert evidence["analects.12.22"][5]["basis"] == "reported"
    assert evidence["analects.13.04"][3]["basis"] == "context"
    next(r for r in pilot.passages if r.passage_id == "analects.12.07").turns[3].speaker = "zigong"
    with pytest.raises(ValueError, match="12.07"):
        parallel_turns(pilot)


def test_bare_replies_and_unrecognized_names_are_unresolved():
    turns = extract_draft_turns("子貢曰。問。曰。答。子路曰。可。", {"子貢": "zigong", "子": "confucius"})
    assert [t["speaker"] for t in turns] == ["zigong", "unresolved", "unresolved"]


def test_scaffold_covers_all_502_passages_and_validates_cleanly(tmp_path):
    doc = scaffold_corpus()
    assert len(doc["passages"]) == 502
    out = tmp_path / "analects-all-502.json"
    out.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    validated = load_pilot(out)
    assert len(validated.passages) == 502
    assert all(not tag.startswith("book-") for row in validated.passages for tag in row.themes)
    index = source_index()
    assert len(index) == 502
    assert index["analects.02.17"]["theme"] == "knowledge"
    assert index["analects.02.17"]["opening"]["speaker"] == "confucius"
    assert index["analects.10.11"]["opening"] is None
    assert index["analects.14.38"]["uncertain"]
    assert all(entry["translationId"] and entry["quote"] for entry in index.values())
    assert all(r.teaching and r.question and r.application and r.focus and r.related
               and len(r.themes) >= 2 for r in validated.passages)
    assert set(parallel_turns(validated)) == set(index)
    narrative = next(r for r in validated.passages if r.passage_id == "analects.05.14")
    assert narrative.focus.subject == "zilu"
    assert narrative.turns[0].attribution == "narration"
    # Seeded pilot entries are preserved verbatim (including curated contextual turns in 12.07).
    p1207 = next(p for p in validated.passages if p.passage_id == "analects.12.07")
    assert len(p1207.turns) == 6
    assert sum(1 for t in p1207.turns if t.attribution == "contextual") == 2


def test_retrieval_api_ignores_drafts_and_indexes_only_approved_teaching(tmp_path):
    base = build_records(BOOKS_DIR, publishable_only=True)
    pub_ids = {r.passage_id for r in base}

    # Isolate approval tests from real decisions in the editor.
    data = json.loads(PILOT.read_bytes())
    for row in data["passages"]:
        row["reviewStatus"] = "draft"
        for key in ("reviewedBy", "reviewedAt", "reviewNote", "approvedSha256"):
            row.pop(key, None)
    ann_file = tmp_path / "approved-pilot.json"
    ann_file.write_text(json.dumps(data), encoding="utf-8")
    assert approved_teaching_records(ann_file, pub_ids) == ()

    target = next(p for p in data["passages"] if p["passageId"] == "analects.05.10")
    target["reviewStatus"] = "approved"
    target["reviewedBy"] = "Jason"
    target["reviewedAt"] = "2026-12-20T22:05:00Z"
    target["teaching"]["en"] = "UniqueApprovedTeachingToken judging deeds over promises."
    target["approvedSha256"] = content_sha256(target)

    other = next(p for p in data["passages"] if p["passageId"] == "analects.01.01")
    other["reviewStatus"] = "needs_revision"
    other["reviewedBy"] = "Jason"
    other["reviewedAt"] = "2026-12-20T22:05:00Z"

    ann_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    approved = approved_teaching_records(ann_file, pub_ids)
    assert len(approved) == 1
    assert approved[0].passage_id == "analects.05.10"
    assert approved[0].field == "approved.teaching"
    edited = json.loads(ann_file.read_bytes())
    next(p for p in edited["passages"] if p["passageId"] == "analects.05.10")["teaching"]["en"] = "Changed later."
    stale = tmp_path / "stale.json"
    stale.write_text(json.dumps(edited), encoding="utf-8")
    assert approved_teaching_records(stale, pub_ids) == ()

    def stub_dense(texts):
        return lambda query: [float(query in text) for text in texts]

    retriever = build_retriever(make_dense=stub_dense, annotations_path=ann_file)
    hits = retriever("UniqueApprovedTeachingToken")
    assert hits[0] == "analects.05.10"
    assert all(pid.startswith("analects.") for pid in hits)
