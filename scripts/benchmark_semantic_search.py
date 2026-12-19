"""Benchmark TF-IDF, BM25, pinned BGE-M3 and reciprocal rank fusion locally."""
import argparse
import hashlib
import json
import math
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from time import perf_counter

from benchmark_search import FIXTURE, bm25_query, build_bm25_index, measure_queries, search_bm25, summarize, timing
from search_analects import SearchResult, build_records, build_tfidf_index, evidence_scores, search, tfidf_query
from validate_corpus import BOOKS_DIR, load_json


MODEL_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
WEIGHTS_SHA256 = "b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38"
DIMENSION = 1024
CHALLENGE = FIXTURE.with_name("semantic-search-challenge.json")
RRF_K = 60
CANDIDATES = 30
PAIR_LIMIT = 20
RERANK_REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
RERANK_SHA256 = "d9e3e081faff1eefb84019509b2f5558fd74c1a05a2c7db22f74174fcedb5286"


def fused_candidates(records, rankings):
    # Ordinals identify the same evidence across indexes built from this record tuple.
    scores = {}
    for ranking in rankings:
        for rank, ordinal in enumerate(ranking[:CANDIDATES], 1):
            scores[ordinal] = scores.get(ordinal, 0.0) + 1 / (RRF_K + rank)
    ordered = sorted(scores, key=lambda i: (-scores[i], i))
    return [(records[i], scores[i]) for i in ordered]


def group_candidates(candidates, limit):
    return rank_dense((r for r, _ in candidates), (s for _, s in candidates), limit)


def rerank(query, candidates, predict, limit):
    records = [record for record, _ in candidates[:PAIR_LIMIT]]
    if not records:
        return []
    scores = predict([(query, record.text) for record in records])
    return rank_dense(records, scores, limit)


def filter_records(records, *, books=(), languages=(), kinds=(), themes=()):
    themes = set(themes)

    def matches(record):
        kind = record.field.partition(".")[0]
        if kind == "classical_chinese_original":
            kind = "original"
        return (
            (not books or int(record.passage_id.split(".")[1]) in books)
            and (not languages or record.language in languages)
            and (not kinds or kind in kinds)
            and (not themes or not themes.isdisjoint(record.themes))
        )

    return tuple(record for record in records if matches(record))


def trace_target(records, lexical, dense, targets):
    def first(items):
        return next((i for i, r in enumerate(items, 1) if r.passage_id in targets), None)

    pool = fused_candidates(records, [lexical, dense])
    return (first(records[i] for i in lexical), first(records[i] for i in dense),
            first(record for record, _ in pool))


def top_evidence(scores, *, lexical=False, limit=CANDIDATES):
    candidates = [(i, score) for i, score in enumerate(scores) if not lexical or score > 0]
    candidates.sort(key=lambda pair: -pair[1])
    return [i for i, _ in candidates[:limit]]


def cached_embeddings(path, fingerprint, texts, encode):
    import numpy as np

    keys = [hashlib.sha256((fingerprint + "\0" + text).encode()).digest() for text in texts]
    vectors = {}
    with closing(sqlite3.connect(path, timeout=30)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS embeddings (key BLOB PRIMARY KEY, vector BLOB NOT NULL)")
        missing = {}
        for key, text in zip(keys, texts, strict=True):
            row = db.execute("SELECT vector FROM embeddings WHERE key = ?", (key,)).fetchone()
            if row and len(row[0]) == DIMENSION * 4:
                vector = np.frombuffer(row[0], dtype="<f4")
                if np.isclose(np.linalg.norm(vector), 1.0, atol=1e-5):
                    vectors[key] = vector
                    continue
            missing[key] = text
        reused = sum(key in vectors for key in keys)
        if missing:
            matrix = np.asarray(encode(list(missing.values())), dtype="<f4")
            if matrix.shape != (len(missing), DIMENSION) or not np.allclose(np.linalg.norm(matrix, axis=1), 1.0, atol=1e-5):
                raise ValueError("Invalid document vectors")
            vectors.update(zip(missing, matrix, strict=True))
            with db:
                db.executemany("INSERT OR REPLACE INTO embeddings VALUES (?, ?)",
                               ((key, vectors[key].tobytes()) for key in missing))
    return np.stack([vectors[key] for key in keys]), reused


def encoder_fingerprint(model_dir):
    digest = hashlib.sha256(f"{MODEL_REVISION}:{WEIGHTS_SHA256}:normalized-float32-v1".encode())
    for name in ("config.json", "modules.json", "sentence_bert_config.json", "1_Pooling/config.json",
                 "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "sentencepiece.bpe.model"):
        digest.update((model_dir / name).read_bytes())
    return digest.hexdigest()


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


def load_reranker(directory, batch_size):
    import torch
    from sentence_transformers import CrossEncoder

    with (directory / "model.safetensors").open("rb") as weights:
        if hashlib.file_digest(weights, "sha256").hexdigest() != RERANK_SHA256:
            raise ValueError("Unexpected BGE reranker weights")
    cross = CrossEncoder(str(directory.resolve()), device="cpu", local_files_only=True,
                         trust_remote_code=False, activation_fn=torch.nn.Identity())

    def predict(pairs):
        return cross.predict(pairs, batch_size=batch_size, show_progress_bar=False)

    return predict


def benchmark_reranking(args, model, candidates, slices, limit, warm_text, scores):
    predict = load_reranker(args.reranker_dir, args.batch_size)

    predict([(slices["held_out"][0]["query"], warm_text)])
    shortlist, reordered = {}, {}
    extra, total = [], []
    for group, items in slices.items():
        print(f"Reranking {len(items)} {group} queries", file=sys.stderr, flush=True)
        for case in items:
            q = case["query"]
            start = perf_counter()
            vector = model.encode(q, normalize_embeddings=True, show_progress_bar=False)
            pool = candidates(q, vector, ("bm25", "bge_m3"))
            ready = perf_counter()
            reordered[q] = rerank(q, pool, predict, limit)
            end = perf_counter()
            shortlist[q] = group_candidates(pool[:PAIR_LIMIT], limit)
            if group != "coverage_diagnostics":
                extra.append(end - ready)
                total.append(end - start)
    for name, results in (("fusion_top20", shortlist), ("reranked", reordered)):
        scores[name] = {group: evaluate_slice(items, lambda q, n: results[q][:n], limit)
                        for group, items in slices.items()}
    return {
        "id": "BAAI/bge-reranker-v2-m3", "revision": RERANK_REVISION,
        "weights_sha256": RERANK_SHA256, "pairs": PAIR_LIMIT, "timed_queries": len(total),
        "rerank_and_group": timing(extra), "end_to_end": timing(total),
    }


def verify_weights(model_dir):
    with (model_dir / "pytorch_model.bin").open("rb") as weights:
        if hashlib.file_digest(weights, "sha256").hexdigest() != WEIGHTS_SHA256:
            raise ValueError("BGE-M3 weights do not match the pinned official SHA-256")


def load_encoder(model_dir):
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(
        str(model_dir.resolve()), device="cpu", local_files_only=True, trust_remote_code=False
    )
    if model.get_sentence_embedding_dimension() != DIMENSION:
        raise ValueError("BGE-M3 must produce 1,024-dimensional embeddings")
    return model


def benchmark(args):
    filters = dict(books=args.book, languages=args.language, kinds=args.kind, themes=args.theme)
    records = filter_records(build_records(BOOKS_DIR, publishable_only=True), **filters)
    if not records:
        return {"filters": filters, "records": 0, "passages": 0, "status": "no_matching_evidence"}

    import numpy as np
    import torch
    from sentence_transformers import __version__ as sentence_transformers_version

    verify_weights(args.model_dir)
    torch.set_num_threads(args.threads)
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
    bm25 = build_bm25_index(records, k1=1.2, b=0.25)
    print("Loading pinned BGE-M3 on CPU", file=sys.stderr, flush=True)
    start = perf_counter()
    model = load_encoder(args.model_dir)
    model_load = perf_counter() - start
    texts = [record.text for record in records]
    embeddings = dict(batch_size=args.batch_size, normalize_embeddings=True, convert_to_numpy=True)

    def encode(batch):
        return model.encode(batch, show_progress_bar=False, **embeddings)

    print(f"Preparing {len(records)} published evidence records", file=sys.stderr, flush=True)
    start = perf_counter()
    if args.cache:
        matrix, reused = cached_embeddings(args.cache, encoder_fingerprint(args.model_dir), texts, encode)
    else:
        matrix, reused = encode(texts), 0
    dense_build = perf_counter() - start
    print(f"Reused {reused} document vectors", file=sys.stderr, flush=True)
    if matrix.shape != (len(records), DIMENSION) or not np.allclose(np.linalg.norm(matrix, axis=1), 1.0, atol=1e-5):
        raise ValueError("Unexpected dense matrix shape or vector norm")
    print(f"Evidence ready in {dense_build:.1f}s. Evaluating and timing queries.", file=sys.stderr, flush=True)

    query_texts = [case["query"] for case in cases]
    query_matrix = model.encode(query_texts, show_progress_bar=False, **embeddings)
    if not np.allclose(np.linalg.norm(query_matrix, axis=1), 1.0, atol=1e-5):
        raise ValueError("Unexpected query vector norm")
    queries = dict(zip(query_texts, query_matrix, strict=True))

    eligible = {r.passage_id for r in records}
    traces = {}
    for group, items in slices.items():
        rows = []
        for case in items:
            q, targets = case["query"], case["relevant_passage_ids"]
            lexical = top_evidence(evidence_scores(bm25.weights, bm25_query(bm25, q)), lexical=True, limit=None)
            dense = top_evidence(np.einsum("ij,j->i", matrix, queries[q]), limit=None)
            bm, bg, fused = trace_target(records, lexical, dense, targets)
            rows.append({"query": q, "eligible": not eligible.isdisjoint(targets),
                         "bm25": bm, "bge_m3": bg, "fusion": fused})
        traces[group] = {"eligible_queries": sum(row["eligible"] for row in rows),
                         "misses": [row for row in rows if row["fusion"] is None or row["fusion"] > PAIR_LIMIT]}

    def dense_search(vector, count):
        return rank_dense(records, np.einsum("ij,j->i", matrix, vector), count)

    def candidates(query, vector, sources):
        rankings = []
        if "tfidf" in sources:
            rankings.append(top_evidence(evidence_scores(tfidf.vectors, tfidf_query(tfidf, query)), lexical=True))
        if "bm25" in sources:
            rankings.append(top_evidence(evidence_scores(bm25.weights, bm25_query(bm25, query)), lexical=True))
        if "bge_m3" in sources:
            rankings.append(top_evidence(np.einsum("ij,j->i", matrix, vector)))
        return fused_candidates(records, rankings)

    def hybrid(query, vector, sources, count):
        return group_candidates(candidates(query, vector, sources), count)

    combinations = (
        ("tfidf", "bge_m3"), ("bm25", "bge_m3"), ("tfidf", "bm25"), ("tfidf", "bm25", "bge_m3"),
    )
    rankers = {
        "tfidf": lambda q, n: search(tfidf, q, n),
        "bm25": lambda q, n: search_bm25(bm25, q, n),
        "bge_m3": lambda q, n: dense_search(queries[q], n),
    }
    for sources in combinations:
        rankers["+".join(sources)] = lambda q, n, sources=sources: hybrid(q, queries[q], sources, n)
    scores = {
        name: {group: evaluate_slice(items, rank, limit) for group, items in slices.items()}
        for name, rank in rankers.items()
    }
    # Time separate single-query encodes after batch warmup, including tokenizer and ranking.
    model.encode(query_texts[0], normalize_embeddings=True, show_progress_bar=False)
    samples = {"tfidf": [], "query_encoding": [], "dense_cosine_and_grouping": [], "dense_end_to_end": []}
    samples["bm25"] = []
    for sources in combinations:
        samples["+".join(sources)] = []
    for _ in range(args.rounds):
        for case in slices["held_out"] + slices["paraphrase_challenge"]:
            query = case["query"]
            start = perf_counter()
            search(tfidf, query, 5)
            samples["tfidf"].append(perf_counter() - start)
            start = perf_counter()
            search_bm25(bm25, query, 5)
            samples["bm25"].append(perf_counter() - start)
            start = perf_counter()
            vector = model.encode(query, normalize_embeddings=True, show_progress_bar=False)
            encoded = perf_counter()
            dense_search(vector, 5)
            end = perf_counter()
            samples["query_encoding"].append(encoded - start)
            samples["dense_cosine_and_grouping"].append(end - encoded)
            samples["dense_end_to_end"].append(end - start)
            for sources in combinations:
                fusion_start = perf_counter()
                hybrid(query, vector, sources, 5)
                elapsed = perf_counter() - fusion_start
                # Each dense combination pays the same measured single-query encoding cost.
                if "bge_m3" in sources:
                    elapsed += encoded - start
                samples["+".join(sources)].append(elapsed)

    reranker = None
    if args.reranker_dir:
        reranker = benchmark_reranking(args, model, candidates, slices, limit, texts[0], scores)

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
        "reused_document_vectors": reused,
        "filters": filters, "shortlist_diagnostics": traces,
        "fusion": {"k": RRF_K, "candidates_per_ranker": CANDIDATES, "weights": "equal"},
        "warm_top_5": {name: timing(values) for name, values in samples.items()},
        "pgvector": pgvector,
        "reranker": reranker,
        **scores,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True, help="local snapshot of the pinned BGE-M3 revision")
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--cache", type=Path, help="local SQLite cache for normalized document embeddings")
    parser.add_argument("--reranker-dir", type=Path, help="optional pinned BGE reranker snapshot")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--book", type=int, choices=range(1, 21), action="append", default=[])
    parser.add_argument("--language", choices=["zh", "zh-Hans", "zh-Latn-pinyin", "en"], action="append", default=[])
    parser.add_argument("--kind", choices=["original", "original_variant", "translation", "scholarly_interpretation"],
                        action="append", default=[])
    parser.add_argument("--theme", action="append", default=[])
    args = parser.parse_args()
    if min(args.threads, args.batch_size, args.rounds) < 1:
        parser.error("threads, batch size, and rounds must be positive")
    print(json.dumps(benchmark(args), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
