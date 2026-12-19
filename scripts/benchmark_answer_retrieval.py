"""Measure passage coverage before generation on the open inference fixture."""
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from benchmark_semantic_search import group_candidates, load_reranker, rerank
from retrieval_api import build_candidates


def benchmark(candidates, predict, cases):
    rows = []
    for case in cases:
        if case["answer"] != "supported":
            continue
        query = case["question"]
        target = "analects." + ".".join(part.zfill(2) for part in case["citation"].split("."))
        start = perf_counter()
        pool = candidates(query)
        fused = group_candidates(pool, max(1, len(pool)))
        middle = perf_counter()
        reordered = rerank(query, pool, predict, len(pool))
        end = perf_counter()

        def rank(hits):
            return next((i for i, hit in enumerate(hits, 1) if hit.passage_id == target), None)

        rows.append(dict(id=case["id"], target=target, fusion=rank(fused), reranked=rank(reordered),
                         fusion_seconds=middle - start, reranked_seconds=end - start))
    report = {"cases": rows}
    for method in ("fusion", "reranked"):
        report[method] = {
            "hits": {k: sum(row[method] is not None and row[method] <= k for row in rows)
                     for k in (3, 5, 10)},
            "median_seconds": median(row[method + "_seconds"] for row in rows),
        }
    return report


if __name__ == "__main__":
    cases = json.loads(Path("evaluations/open-inference.json").read_bytes())
    candidates = build_candidates()
    predict = load_reranker(Path(".venv/semantic-assets/reranker"), 8)
    predict([("study", "學而時習之")])
    print(json.dumps(benchmark(candidates, predict, cases), indent=2))
