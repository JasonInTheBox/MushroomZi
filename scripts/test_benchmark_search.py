import math

from benchmark_search import build_bm25_index, search_bm25
from search_analects import TextRecord


def test_bm25_length_normalization_and_passage_deduplication():
    records = (
        TextRecord("analects.01.02", "translation.en", "virtue virtue", "", "", "", ""),
        TextRecord("analects.01.02", "translation.en", "virtue longer record", "", "", "", ""),
        TextRecord("analects.01.01", "translation.en", "virtue over a much longer record", "", "", "", ""),
    )
    result = search_bm25(build_bm25_index(records, k1=1.2, b=0.75), "virtue virtue", 5)
    idf = math.log1p(0.5 / 3.5)
    expected = idf * 2 * 2.2 / (2 + 1.2 * (0.25 + 0.75 * 2 / (11 / 3)))
    assert [item.passage_id for item in result] == ["analects.01.02", "analects.01.01"]
    assert result[0].evidence == records[0]
    assert math.isclose(result[0].score, expected)


def test_bm25_ignores_unknown_terms_and_uses_the_baseline_tie_break():
    records = tuple(
        TextRecord(id, "original", "道德", "", "", "", "")
        for id in ("analects.01.02", "analects.01.01")
    )
    index = build_bm25_index(records, k1=1.2, b=0.75)
    assert search_bm25(index, "zebra", 5) == []
    assert search_bm25(index, "道德", 1)[0].passage_id == "analects.01.01"
