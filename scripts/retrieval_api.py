"""Operator-only API with a resident CPU index and local or tunneled Ollama."""
import os
from pathlib import Path

from benchmark_search import bm25_query, build_bm25_index
from benchmark_semantic_search import (
    cached_embeddings, encoder_fingerprint, fused_candidates, group_candidates, load_encoder, top_evidence,
    verify_weights,
)
from passage_annotations import load_pilot
from search_analects import BOOKS_DIR, TextRecord, build_records, evidence_scores


def approved_teaching_records(annotations_path: Path | None, publishable_ids: set[str]) -> tuple[TextRecord, ...]:
    """Load only editorially approved bilingual teaching records for joint-pool retrieval (Phase 9A.6)."""
    if annotations_path is None or not annotations_path.exists():
        return ()
    pilot = load_pilot(annotations_path)
    records = []
    for row in pilot.passages:
        if row.review_status != "approved" or row.passage_id not in publishable_ids:
            continue
        records.append(TextRecord(
            passage_id=row.passage_id,
            field="approved.teaching",
            text=f"{row.teaching.en} {row.teaching.zh}",
            author=row.reviewed_by or "Editorial review",
            source_title="",
            source_url="",
            citation="",
        ))
    return tuple(records)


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


def build_candidates(make_dense=dense_scorer, annotations_path: Path | None = None):
    records = build_records(BOOKS_DIR, publishable_only=True)
    publishable_ids = {r.passage_id for r in records}
    records = records + approved_teaching_records(annotations_path, publishable_ids)
    bm25 = build_bm25_index(records, k1=1.2, b=0.25)
    dense = make_dense([record.text for record in records])

    def candidates(query):
        lexical = evidence_scores(bm25.weights, bm25_query(bm25, query))
        rankings = [top_evidence(lexical, lexical=True), top_evidence(dense(query))]
        return fused_candidates(records, rankings)

    return candidates


def build_retriever(make_dense=dense_scorer, annotations_path: Path | None = None):
    candidates = build_candidates(make_dense, annotations_path=annotations_path)

    def retrieve(query):
        hits = group_candidates(candidates(query), 3)
        return [hit.passage_id for hit in hits]

    return retrieve


def create_app(annotations_path: Path | None = None):
    from mushroom_api import create_app as api

    resolved = annotations_path or (
        Path(os.getenv("MUSHROOM_ZI_ANNOTATIONS_PATH", "")) if os.getenv("MUSHROOM_ZI_ANNOTATIONS_PATH") else None
    )
    return api(retrieve=build_retriever(annotations_path=resolved), annotations_path=resolved)
