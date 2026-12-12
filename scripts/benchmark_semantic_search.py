"""Benchmark pinned BGE-M3 dense retrieval against the existing TF-IDF ranker."""
import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from time import perf_counter

from benchmark_search import FIXTURE, measure_queries, summarize, timing
from search_analects import SearchResult, build_records, build_tfidf_index, search
from validate_corpus import BOOKS_DIR, load_json


MODEL_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
WEIGHTS_SHA256 = "b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38"
DIMENSION = 1024
CHALLENGE = FIXTURE.with_name("semantic-search-challenge.json")


def rank_dense(records, similarities, limit):
    if limit < 1:
        raise ValueError("limit must be positive")
    best = {}
    for record, value in zip(records, similarities, strict=True):
        score = float(value)
        if not math.isfinite(score):
            raise ValueError("dense score must be finite")
        previous = best.get(record.passage_id)
        if previous is None or score > previous.score:
            best[record.passage_id] = SearchResult(record.passage_id, score, record)
    return sorted(best.values(), key=lambda result: (-result.score, result.passage_id))[:limit]


def evaluate_slice(cases, rank, limit):
    rows = measure_queries(cases, rank, limit)
    return {
        **summarize(rows),
        "by_language": {
            language: summarize([row for row in rows if row["language"] == language])
            for language in sorted({row["language"] for row in rows})
        },
        "per_query": rows,
    }


def verify_pgvector(dsn, records, matrix, queries, expected):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict

    # Keep the optional SQL check on loopback and roll back the extension and fixture.
    params = conninfo_to_dict(dsn)
    loopback = {"127.0.0.1", "::1"}
    if params.get("host") not in loopback or params.get("hostaddr", params.get("host")) not in loopback:
        raise ValueError("pgvector verification requires an explicit loopback database address")
    samples = []
    mismatches = []
    with psycopg.connect(dsn) as connection, connection.cursor() as cursor:
        try:
            cursor.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions")
            cursor.execute(
                "SELECT n.nspname, e.extversion FROM pg_extension e "
                "JOIN pg_namespace n ON n.oid = e.extnamespace WHERE e.extname = 'vector'"
            )
            namespace, version = cursor.fetchone()
            schema = sql.Identifier(namespace)
            cursor.execute(sql.SQL(
                "CREATE TEMP TABLE semantic_benchmark (ordinal integer, embedding {}.vector(1024))"
            ).format(schema))
            with cursor.copy("COPY semantic_benchmark FROM STDIN") as copy:
                for ordinal, vector in enumerate(matrix):
                    copy.write_row((ordinal, json.dumps(vector.tolist())))
            statement = sql.SQL(
                "SELECT ordinal, 1 - (embedding OPERATOR({}.<=>) %s::{}.vector) AS similarity "
                "FROM semantic_benchmark ORDER BY similarity DESC, ordinal"
            ).format(schema, schema)
            for query, vector in queries.items():
                argument = json.dumps(vector.tolist())
                start = perf_counter()
                cursor.execute(statement, (argument,))
                rows = cursor.fetchall()
                result = rank_dense((records[ordinal] for ordinal, _ in rows), (score for _, score in rows), 5)
                samples.append(perf_counter() - start)
                if [item.passage_id for item in result] != expected[query]:
                    mismatches.append(query)
        finally:
            connection.rollback()
    return {"version": version, "queries": len(queries), "top_5_mismatches": mismatches,
            "cosine_round_trip_and_grouping": timing(samples)}


def benchmark(args):
    import numpy as np
    import torch
    from sentence_transformers import SentenceTransformer, __version__ as sentence_transformers_version

    with (args.model_dir / "pytorch_model.bin").open("rb") as weights:
        if hashlib.file_digest(weights, "sha256").hexdigest() != WEIGHTS_SHA256:
            raise ValueError("BGE-M3 weights do not match the pinned official SHA-256")
    torch.set_num_threads(args.threads)
    records = build_records(BOOKS_DIR, publishable_only=True)
    evidence = json.dumps([(r.passage_id, r.field, r.text) for r in records], ensure_ascii=False, separators=(",", ":"))
    evidence_digest = hashlib.sha256(evidence.encode("utf-8")).hexdigest()
    limit = len({record.passage_id for record in records})
    fixture = load_json(FIXTURE)
    slices = {
        "held_out": fixture["held_out"],
        "paraphrase_challenge": load_json(CHALLENGE),
        "coverage_diagnostics": fixture["coverage_diagnostics"],
    }
    cases = [case for group in slices.values() for case in group]

    start = perf_counter()
    tfidf = build_tfidf_index(records)
    tfidf_build = perf_counter() - start
    print("Loading pinned BGE-M3 on CPU", file=sys.stderr, flush=True)
    start = perf_counter()
    model = SentenceTransformer(
        str(args.model_dir.resolve()), device="cpu", local_files_only=True, trust_remote_code=False
    )
    model_load = perf_counter() - start
    if model.get_sentence_embedding_dimension() != DIMENSION:
        raise ValueError("BGE-M3 must produce 1,024-dimensional embeddings")
    texts = [record.text for record in records]
    embeddings = dict(batch_size=args.batch_size, normalize_embeddings=True, convert_to_numpy=True)
    print(f"Encoding {len(records)} published evidence records", file=sys.stderr, flush=True)
    start = perf_counter()
    matrix = model.encode(texts, show_progress_bar=False, **embeddings)
    dense_build = perf_counter() - start
    if matrix.shape != (len(records), DIMENSION) or not np.allclose(np.linalg.norm(matrix, axis=1), 1.0, atol=1e-5):
        raise ValueError("Unexpected dense matrix shape or vector norm")
    print(f"Evidence encoded in {dense_build:.1f}s. Evaluating and timing queries.", file=sys.stderr, flush=True)

    query_texts = [case["query"] for case in cases]
    query_matrix = model.encode(query_texts, show_progress_bar=False, **embeddings)
    if not np.allclose(np.linalg.norm(query_matrix, axis=1), 1.0, atol=1e-5):
        raise ValueError("Unexpected query vector norm")
    queries = dict(zip(query_texts, query_matrix, strict=True))

    def dense_search(vector, count):
        return rank_dense(records, np.einsum("ij,j->i", matrix, vector), count)

    rankers = {"tfidf": lambda q, n: search(tfidf, q, n), "bge_m3": lambda q, n: dense_search(queries[q], n)}
    scores = {
        name: {group: evaluate_slice(items, rank, limit) for group, items in slices.items()}
        for name, rank in rankers.items()
    }
    # Time separate single-query encodes after batch warmup, including tokenizer and ranking.
    model.encode(query_texts[0], normalize_embeddings=True, show_progress_bar=False)
    samples = {"tfidf": [], "query_encoding": [], "dense_cosine_and_grouping": [], "dense_end_to_end": []}
    for _ in range(args.rounds):
        for case in slices["held_out"] + slices["paraphrase_challenge"]:
            query = case["query"]
            start = perf_counter()
            search(tfidf, query, 5)
            samples["tfidf"].append(perf_counter() - start)
            start = perf_counter()
            vector = model.encode(query, normalize_embeddings=True, show_progress_bar=False)
            encoded = perf_counter()
            dense_search(vector, 5)
            end = perf_counter()
            samples["query_encoding"].append(encoded - start)
            samples["dense_cosine_and_grouping"].append(end - encoded)
            samples["dense_end_to_end"].append(end - start)

    expected = {
        row["query"]: row["top_5"] for group in scores["bge_m3"].values() for row in group["per_query"]
    }
    dsn = os.getenv("MUSHROOM_ZI_SEMANTIC_DATABASE_URL")
    pgvector = verify_pgvector(dsn, records, matrix, queries, expected) if dsn else None
    return {
        "evidence_sha256": evidence_digest, "records": len(records), "passages": limit,
        "model": {
            "id": "BAAI/bge-m3", "revision": MODEL_REVISION, "weights_sha256": WEIGHTS_SHA256,
            "dimension": DIMENSION, "max_sequence_length": model.max_seq_length,
            "dtype": str(matrix.dtype), "batch_size": args.batch_size, "cpu_threads": args.threads,
            "torch_version": torch.__version__, "sentence_transformers_version": sentence_transformers_version,
            "load_seconds": model_load, "document_encode_seconds": dense_build, "matrix_bytes": matrix.nbytes,
        },
        "tfidf_build_seconds": tfidf_build, "query_timing_rounds": args.rounds,
        "warm_top_5": {name: timing(values) for name, values in samples.items()},
        "pgvector": pgvector,
        **scores,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True, help="local snapshot of the pinned BGE-M3 revision")
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    if min(args.threads, args.batch_size, args.rounds) < 1:
        parser.error("threads, batch size, and rounds must be positive")
    print(json.dumps(benchmark(args), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
