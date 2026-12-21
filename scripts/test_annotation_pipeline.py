"""Tests for Phase 9A.5 502-passage scaffolding and Phase 9A.6 approved-only assistant integration."""
import json

from passage_annotations import PILOT, load_pilot
from retrieval_api import approved_teaching_records, build_retriever
from scaffold_annotations import scaffold_corpus
from search_analects import BOOKS_DIR, build_records


def test_scaffold_covers_all_502_passages_and_validates_cleanly(tmp_path):
    doc = scaffold_corpus()
    assert len(doc["passages"]) == 502
    out = tmp_path / "analects-all-502.json"
    out.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    validated = load_pilot(out)
    assert len(validated.passages) == 502
    # Seeded pilot entries are preserved verbatim (including curated contextual turns in 12.07).
    p1207 = next(p for p in validated.passages if p.passage_id == "analects.12.07")
    assert len(p1207.turns) == 6
    assert sum(1 for t in p1207.turns if t.attribution == "contextual") == 2


def test_retrieval_api_ignores_drafts_and_indexes_only_approved_teaching(tmp_path):
    base = build_records(BOOKS_DIR, publishable_only=True)
    pub_ids = {r.passage_id for r in base}

    # Pilot file has only drafts -> zero records added.
    assert approved_teaching_records(PILOT, pub_ids) == ()

    # Approve one passage with a unique teaching phrase; keep another as needs_revision.
    data = json.loads(PILOT.read_bytes())
    target = next(p for p in data["passages"] if p["passageId"] == "analects.05.10")
    target["reviewStatus"] = "approved"
    target["reviewedBy"] = "Jason"
    target["reviewedAt"] = "2026-12-20T22:05:00Z"
    target["teaching"]["en"] = "UniqueApprovedTeachingToken judging deeds over promises."

    other = next(p for p in data["passages"] if p["passageId"] == "analects.01.01")
    other["reviewStatus"] = "needs_revision"
    other["reviewedBy"] = "Jason"
    other["reviewedAt"] = "2026-12-20T22:05:00Z"

    ann_file = tmp_path / "approved-pilot.json"
    ann_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    approved = approved_teaching_records(ann_file, pub_ids)
    assert len(approved) == 1
    assert approved[0].passage_id == "analects.05.10"
    assert approved[0].field == "approved.teaching"

    def stub_dense(texts):
        return lambda query: [float(query in text) for text in texts]

    retriever = build_retriever(make_dense=stub_dense, annotations_path=ann_file)
    hits = retriever("UniqueApprovedTeachingToken")
    assert hits[0] == "analects.05.10"
    assert all(pid.startswith("analects.") for pid in hits)
