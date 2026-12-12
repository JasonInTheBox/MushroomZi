import pytest

from benchmark_semantic_search import rank_dense
from search_analects import TextRecord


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
