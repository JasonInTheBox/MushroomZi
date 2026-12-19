"""Operator-only API with a resident CPU index and local or tunneled Ollama."""
from pathlib import Path

from benchmark_search import bm25_query, build_bm25_index
from benchmark_semantic_search import (
    cached_embeddings, encoder_fingerprint, fused_candidates, group_candidates, load_encoder, top_evidence,
    verify_weights,
)
from search_analects import BOOKS_DIR, build_records, evidence_scores


def dense_scorer(texts):
    import numpy as np
    import torch

    assets = Path(".venv/semantic-assets")
    directory = assets / "model"
    torch.set_num_threads(8)
    verify_weights(directory)
    model = load_encoder(directory)

    def encode(batch):
        return model.encode(batch, batch_size=8, normalize_embeddings=True,
                            convert_to_numpy=True, show_progress_bar=False)

    matrix, _ = cached_embeddings(assets / "documents.sqlite", encoder_fingerprint(directory), texts, encode)
    return lambda query: np.einsum("ij,j->i", matrix, encode([query])[0])


def build_candidates(make_dense=dense_scorer):
    records = build_records(BOOKS_DIR, publishable_only=True)
    bm25 = build_bm25_index(records, k1=1.2, b=0.25)
    dense = make_dense([record.text for record in records])

    def candidates(query):
        lexical = evidence_scores(bm25.weights, bm25_query(bm25, query))
        rankings = [top_evidence(lexical, lexical=True), top_evidence(dense(query))]
        return fused_candidates(records, rankings)

    return candidates


def build_retriever(make_dense=dense_scorer):
    candidates = build_candidates(make_dense)

    def retrieve(query):
        hits = group_candidates(candidates(query), 3)
        return [hit.passage_id for hit in hits]

    return retrieve


def create_app():
    from mushroom_api import create_app as api

    return api(retrieve=build_retriever())
