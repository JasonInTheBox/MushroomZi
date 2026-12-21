"""Tests for Phase 9A.3 independent bilingual retrieval fixture and field ablation."""
import json
from pathlib import Path

from benchmark_annotations import INDEPENDENT_FIXTURE, benchmark_independent, cases, independent_variants
from passage_annotations import load_pilot
from search_analects import BOOKS_DIR, build_records


def test_independent_fixture_is_balanced_disjoint_and_valid():
    pilot = load_pilot()
    pilot_ids = {p.passage_id for p in pilot.passages}
    corpus_ids = {
        item["id"]
        for path in sorted(BOOKS_DIR.glob("book-*.json"))
        for item in json.loads(path.read_bytes())["passages"]
    }
    rows = json.loads(INDEPENDENT_FIXTURE.read_bytes())
    assert len(rows) == 16

    annotated = [r for r in rows if r["slice"] == "annotated"]
    unannotated = [r for r in rows if r["slice"] == "unannotated"]
    assert len(annotated) == 8 and len(unannotated) == 8
    assert {r["language"] for r in annotated} == {"en", "zh"}
    assert {r["language"] for r in unannotated} == {"en", "zh"}

    # Collect every existing query/question across pilot drafts and prior fixtures to prevent leakage.
    existing_queries = {q.casefold().strip() for _, _, q, _, _ in cases()}
    for p in pilot.passages:
        existing_queries.add(p.question.en.casefold().strip())
        existing_queries.add(p.question.zh.casefold().strip())
    for extra in ("evaluations/grounding-pairs.json", "scripts/fixtures/semantic-search-challenge.json"):
        p = Path(extra)
        if p.exists():
            data = json.loads(p.read_bytes())
            items = data if isinstance(data, list) else data.get("queries", [])
            for item in items:
                text = item.get("question") or item.get("query") or ""
                if text.strip():
                    existing_queries.add(text.casefold().strip())

    seen_ids = set()
    for row in rows:
        assert row["id"] not in seen_ids
        seen_ids.add(row["id"])
        assert row["query"].casefold().strip() not in existing_queries
        targets = set(row["relevantPassageIds"])
        assert targets and targets <= corpus_ids
        if row["slice"] == "annotated":
            assert targets <= pilot_ids
        else:
            assert targets.isdisjoint(pilot_ids)


def test_independent_variants_and_ablation_runner():
    pilot = load_pilot()
    base = build_records(BOOKS_DIR, publishable_only=True)
    variants_map = dict(independent_variants(base, pilot))

    assert list(variants_map) == [
        "baseline", "only.themes", "only.teaching", "only.application",
        "only.question", "only.participants", "only.related", "all",
    ]
    for name, recs in variants_map.items():
        assert recs[:len(base)] == base
        if name.startswith("only."):
            field = name.removeprefix("only.")
            assert all(r.field == f"draft.{field}" for r in recs[len(base):])

    # Run ablation end-to-end with a fast deterministic scorer.
    def stub_dense(texts):
        return lambda query: [float(query[:4] in t) for t in texts]

    result = benchmark_independent(pilot, make_dense=stub_dense)
    assert set(result["summary"]) == set(variants_map) | {"adaptive.teaching"}
    for stats in result["summary"].values():
        assert stats["annotated"]["queries"] == 8
        assert stats["unannotated"]["queries"] == 8
        assert "regressionsVsBaseline" in stats["unannotated"]
