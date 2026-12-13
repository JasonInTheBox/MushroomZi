"""Compare TF-IDF and BM25 on the published Analects evidence records."""
import argparse
import hashlib
import json
import math
import sys
from collections import Counter
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from statistics import median
from time import perf_counter

from search_analects import (
    TextRecord, build_records, build_tfidf_index, rank_passages, search, tokenize,
)
from validate_corpus import BOOKS_DIR, load_json


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "bilingual-search-benchmark.json"
PARAMETERS = tuple(product((1.2, 0.8, 1.6), (0.75, 0.25, 0.5, 1.0)))


@dataclass(frozen=True)
class BM25Index:
    records: tuple[TextRecord, ...]
    weights: tuple[dict[str, float], ...]
    vocabulary: frozenset[str]


def build_bm25_index(records: tuple[TextRecord, ...], *, k1: float, b: float) -> BM25Index:
    counts_by_record = [Counter(tokenize(record.text)) for record in records]
    lengths = [sum(counts.values()) for counts in counts_by_record]
    total = len(records)
    mean_length = sum(lengths) / total if total and any(lengths) else 1
    frequencies = Counter(term for counts in counts_by_record for term in counts)
    idf = {
        term: math.log1p((total - frequency + 0.5) / (frequency + 0.5))
        for term, frequency in frequencies.items()
    }
    weights = []
    for length, counts in zip(lengths, counts_by_record, strict=True):
        normalizer = k1 * (1 - b + b * length / mean_length)
        weights.append({
            term: idf[term] * count * (k1 + 1) / (count + normalizer)
            for term, count in counts.items()
        })
    return BM25Index(records, tuple(weights), frozenset(idf))


def bm25_query(index: BM25Index, query: str):
    return dict.fromkeys((term for term in tokenize(query) if term in index.vocabulary), 1.0)


def search_bm25(index: BM25Index, query: str, limit: int = 5):
    return rank_passages(index.records, index.weights, bm25_query(index, query), limit)


def measure_queries(cases, rank, limit):
    rows = []
    for case in cases:
        relevant = set(case["relevant_passage_ids"])
        passages = [item.passage_id for item in rank(case["query"], limit)]
        first = next((i for i, passage in enumerate(passages, 1) if passage in relevant), None)
        rows.append({**case, "rank": first, "top_5": passages[:5]})
    return rows


def summarize(rows):
    ranks = [row["rank"] for row in rows]
    return {
        "queries": len(rows),
        "hit_at_1": sum(rank == 1 for rank in ranks) / len(rows),
        "hit_at_5": sum(rank is not None and rank <= 5 for rank in ranks) / len(rows),
        "mrr": sum(1 / rank for rank in ranks if rank is not None) / len(rows),
    }


def timing(samples):
    p95 = sorted(samples)[math.ceil(0.95 * len(samples)) - 1]
    return {"p50_ms": median(samples) * 1000, "p95_ms": p95 * 1000}


def benchmark(records, fixture, rounds):
    limit = len({record.passage_id for record in records})
    grid = []
    for k1, b in PARAMETERS:
        index = build_bm25_index(records, k1=k1, b=b)
        rows = measure_queries(fixture["dev"], lambda q, n: search_bm25(index, q, n), limit)
        grid.append({"k1": k1, "b": b, **summarize(rows)})
    winner = max(grid, key=lambda run: (run["mrr"], run["hit_at_5"]))
    builders = {
        "tfidf": lambda: build_tfidf_index(records),
        "bm25": lambda: build_bm25_index(records, k1=winner["k1"], b=winner["b"]),
    }
    builds = {name: [] for name in builders}
    indexes = {}
    for run in range(7):
        for name in tuple(builders)[::(-1 if run % 2 else 1)]:
            start = perf_counter()
            indexes[name] = builders[name]()
            builds[name].append(perf_counter() - start)
    rankers = {
        "tfidf": lambda q, n: search(indexes["tfidf"], q, n),
        "bm25": lambda q, n: search_bm25(indexes["bm25"], q, n),
    }
    report = {}
    query_times = {name: [] for name in builders}
    held_out = fixture["held_out"]
    for name, rank in rankers.items():
        rows = measure_queries(held_out, rank, limit)
        report[name] = {
            "index_build": timing(builds[name]),
            "dev": summarize(measure_queries(fixture["dev"], rank, limit)),
            "held_out": summarize(rows),
            "by_language": {
                lang: summarize([row for row in rows if row["language"] == lang])
                for lang in sorted({row["language"] for row in rows})
            },
            "held_out_queries": rows,
            "coverage_diagnostics": measure_queries(fixture["coverage_diagnostics"], rank, limit),
        }
        for case in held_out:
            rank(case["query"], 5)
    for run in range(rounds):
        for case in held_out:
            for name in tuple(rankers)[::(-1 if run % 2 else 1)]:
                start = perf_counter()
                rankers[name](case["query"], 5)
                query_times[name].append(perf_counter() - start)
    for name in rankers:
        report[name]["warm_top_5"] = timing(query_times[name])
    evidence = json.dumps([(r.passage_id, r.field, r.text) for r in records], ensure_ascii=False, separators=(",", ":"))
    return {
        "records": len(records),
        "passages": limit,
        "evidence_sha256": hashlib.sha256(evidence.encode()).hexdigest(),
        "records_by_field": dict(sorted(Counter(record.field for record in records).items())),
        "query_timing_rounds": rounds,
        "bm25_dev_grid": grid,
        "selected_bm25": {key: winner[key] for key in ("k1", "b")},
        **report,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=30, help="timed passes through the held-out queries")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    records = build_records(BOOKS_DIR, publishable_only=True)
    fixture = load_json(FIXTURE)
    print(json.dumps(benchmark(records, fixture, args.rounds), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
