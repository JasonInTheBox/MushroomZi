import pytest

from benchmark_semantic_search import (
    cached_embeddings, fused_candidates, group_candidates, rank_dense, rerank, top_evidence,
)
from search_analects import TextRecord


def test_answer_depth_uses_unique_passages_and_skips_unsupported_questions():
    from benchmark_answer_retrieval import benchmark

    pool = [(TextRecord(f"analects.01.{i:02}", "original", str(i), "", "", "", ""), 10-i)
            for i in (1, 1, 2, 3, 4, 5, 6)]
    cases = [{"answer": "unknown"}, {"answer": "supported", "question": "q", "citation": "1.6", "id": "six"}]
    report = benchmark(lambda _: pool, lambda pairs: [float(text) for _, text in pairs], cases)
    assert report["fusion"]["hits"] == {3: 0, 5: 0, 10: 1}
    assert report["reranked"]["hits"] == {3: 1, 5: 1, 10: 1}
    assert report["cases"][0]["fusion"] == 6


def test_retriever_indexes_publishable_text_and_groups_passages(tmp_path, monkeypatch):
    import json
    from retrieval_api import build_retriever
    from search_analects import BOOKS_DIR

    book = json.loads(sorted(BOOKS_DIR.glob("book-*.json"))[0].read_bytes())
    translation = book["passages"][0]["translations"][0]
    translation.update(text="Withheld wording", rights={"reuseStatus": "unverified"})
    (tmp_path / "book-01.json").write_text(json.dumps(book), encoding="utf-8")
    monkeypatch.setattr("retrieval_api.BOOKS_DIR", tmp_path)

    def dense(texts):
        assert "Withheld wording" not in texts
        return lambda query: [float("患不知人也" in text) for text in texts]

    ids = build_retriever(dense)("患不知人也")
    assert ids[0] == "analects.01.16"
    assert len(ids) == len(set(ids)) == 3


def test_metadata_filters_intersect_dimensions_and_allow_multiple_values():
    from benchmark_semantic_search import filter_records
    from search_analects import BOOKS_DIR, build_records

    records = build_records(BOOKS_DIR, publishable_only=True)
    assert filter_records(records) == records
    selected = filter_records(records, books=[1, 2], languages=["en"], kinds=["translation"],
                              themes=["learning", "practice"])
    assert [(r.passage_id, r.field) for r in selected] == [("analects.01.01", "translation.en")]
    assert not filter_records(records, books=[2], themes=["learning"])
    assert not filter_records(records, languages=["en"], kinds=["original"])
    assert len(filter_records(records, languages=["zh-Hans", "zh-Latn-pinyin"])) == 2


def test_shortlist_trace_separates_retrieval_and_fusion_misses():
    from benchmark_semantic_search import trace_target

    records = [TextRecord(str(i), "original", str(i), "", "", "", "") for i in range(32)]
    ranking = list(range(32))
    assert trace_target(records, ranking, ranking, ["20"]) == (21, 21, 21)
    assert trace_target(records, [], ranking, ["31"]) == (None, 32, None)


def test_rerank_scores_only_twenty_fused_records_before_grouping():
    records = [TextRecord(str(i // 2), "original", str(i), "", "", "", "") for i in range(22)]
    candidates = fused_candidates(records, [list(range(22)), [19]])
    pairs = []

    def predict(batch):
        pairs.extend(batch)
        return [float(text) for _, text in batch]

    hits = rerank("query", candidates, predict, 2)
    assert pairs == [("query", str(i)) for i in [19, *range(19)]]
    assert [hit.evidence.text for hit in hits] == ["19", "17"]
    assert rerank("query", [], predict, 5) == []
    with pytest.raises(ValueError):
        rerank("query", candidates, lambda batch: [1], 5)


def test_cache_reuses_unchanged_text_and_invalidates_modified_inputs(tmp_path):
    np = pytest.importorskip("numpy")

    encoded = []

    def encode(texts):
        encoded.extend(texts)
        return np.eye(1024, dtype="float32")[[len(text) for text in texts]]

    cache = tmp_path / "vectors.sqlite"
    first, _ = cached_embeddings(cache, "v1", ["first", "second"], encode)
    second, reused = cached_embeddings(cache, "v1", ["second", "new"], encode)
    assert reused == 1
    assert np.array_equal(first[1], second[0])
    assert encoded == ["first", "second", "new"]
    _, reused = cached_embeddings(cache, "v2", ["second"], encode)
    assert reused == 0


def test_candidates_skip_lexical_misses_and_keep_stable_cutoff():
    assert top_evidence([0, 1, 0, 2], lexical=True) == [3, 1]
    assert top_evidence([-1, 0, -2]) == [1, 0, 2]
    assert top_evidence([1] * 31) == list(range(30))


def test_fusion_combines_identical_evidence_before_grouping_passages():
    records = (
        TextRecord("a", "original", "甲", "", "", "", ""),
        TextRecord("a", "translation.en", "first", "", "", "", ""),
        TextRecord("b", "original", "乙", "", "", "", ""),
    )
    hits = group_candidates(fused_candidates(records, [[0, 2], [1, 2]]), 5)
    assert [hit.passage_id for hit in hits] == ["b", "a"]
    assert hits[0].score == pytest.approx(2 / 62)
    assert hits[1].score == pytest.approx(1 / 61)
    assert hits[1].evidence is records[0]
    assert group_candidates(fused_candidates(records, [[], []]), 5) == []


def test_dense_ranking_uses_best_evidence_then_passage_id_for_ties():
    records = tuple(
        TextRecord(f"analects.01.{number}", "original", "原文", "", "", "", "")
        for number in ("03", "02", "01", "02", "04")
    )
    results = rank_dense(records, [0.7, 0.2, 0.7, 0.9, -0.1], 4)
    assert [item.passage_id for item in results] == [
        "analects.01.02", "analects.01.01", "analects.01.03", "analects.01.04",
    ]
    assert results[0].evidence is records[3]


def test_dense_ranking_rejects_misaligned_and_nonfinite_scores():
    record = TextRecord("analects.01.01", "original", "原文", "", "", "", "")
    with pytest.raises(ValueError):
        rank_dense((record,), [], 1)
    with pytest.raises(ValueError):
        rank_dense((record,), [float("nan")], 1)
