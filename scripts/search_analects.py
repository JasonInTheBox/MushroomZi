"""Search the local Analects corpus with a small TF-IDF baseline."""
import argparse
import json
import math
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from corpus_models import is_publishable
from validate_corpus import BOOKS_DIR, load_json


EVALUATION_PATH = Path(__file__).resolve().parent / "fixtures" / "search-evaluation.json"


@dataclass(frozen=True)
class TextRecord:
    passage_id: str
    field: str
    text: str
    author: str
    source_title: str
    source_url: str
    citation: str
    themes: tuple[str, ...] = ()
    language: str = ""


@dataclass(frozen=True)
class SearchIndex:
    records: tuple[TextRecord, ...]
    idf: dict[str, float]
    vectors: tuple[dict[str, float], ...]


@dataclass(frozen=True)
class SearchResult:
    passage_id: str
    score: float
    evidence: TextRecord


def _is_han(character: str) -> bool:
    name = unicodedata.name(character, "")
    return name.startswith(("CJK UNIFIED IDEOGRAPH", "CJK COMPATIBILITY IDEOGRAPH"))


def tokenize(text: str) -> list[str]:
    """Keep Latin words whole and add Chinese character unigrams and bigrams."""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    tokens = []
    run = []
    run_kind = None

    def flush():
        if not run:
            return
        value = "".join(run)
        if run_kind == "han":
            tokens.extend(value)
            tokens.extend(value[index:index + 2] for index in range(len(value) - 1))
        else:
            tokens.append(value)
        run.clear()

    for character in normalized:
        if _is_han(character):
            kind = "han"
        elif character.isalpha() or character.isdigit():
            kind = "word"
        else:
            flush()
            run_kind = None
            continue

        if run_kind != kind:
            flush()
            run_kind = kind
        run.append(character)

    flush()
    return tokens


def _unit_vector(counts: Counter, idf: dict[str, float]) -> dict[str, float]:
    weights = {
        term: (1 + math.log(count)) * idf[term]
        for term, count in counts.items()
        if term in idf
    }
    norm = math.sqrt(sum(weight * weight for weight in weights.values()))
    if not norm:
        return {}
    return {term: weight / norm for term, weight in weights.items()}


def build_records(books_dir: Path, publishable_only: bool = False) -> tuple[TextRecord, ...]:
    records = []
    book_paths = sorted(books_dir.glob("book-*.json"))
    if not book_paths:
        raise FileNotFoundError(f"No book JSON files found in {books_dir}")

    def add(passage, field, text, author, source_title, source_url, citation, language):
        if text and text.strip() and tokenize(text):
            records.append(
                TextRecord(
                    passage["id"],
                    field,
                    text,
                    author,
                    source_title,
                    source_url,
                    citation,
                    tuple(passage.get("themes", ())),
                    language,
                )
            )

    for path in book_paths:
        book = load_json(path)
        for passage in book.get("passages", []):
            original = passage.get("original", {})
            original_source = original.get("source", {})
            source_title = original_source.get("title", "")
            source_url = original_source.get("url", "")
            source_author = original_source.get("author", source_title or "The Analects")
            source_citation = original_source.get("citation", "")
            add(
                passage,
                "classical_chinese_original",
                original.get("text", ""),
                source_author,
                source_title,
                source_url,
                source_citation,
                original.get("language", "zh"),
            )

            variants = original.get("variants", {})
            for variant in ("simplified", "pinyin"):
                add(
                    passage,
                    f"original_variant.{variant}",
                    variants.get(variant, ""),
                    source_author,
                    source_title,
                    source_url,
                    source_citation,
                    "zh-Hans" if variant == "simplified" else "zh-Latn-pinyin",
                )

            for translation in passage.get("translations", []):
                if publishable_only and not is_publishable(translation):
                    continue
                source = translation.get("source", {})
                add(
                    passage,
                    f"translation.{translation.get('language', '')}",
                    translation.get("text", ""),
                    translation.get("translator", ""),
                    source.get("title", ""),
                    source.get("url", ""),
                    source.get("citation", ""),
                    translation.get("language", ""),
                )

            for item in passage.get("commentary", []):
                if item.get("kind") != "scholarly_interpretation":
                    continue
                if publishable_only and not is_publishable(item):
                    continue
                source = item.get("source", {})
                text = "\n".join(value for value in (item.get("text", ""), item.get("context", "")) if value)
                add(
                    passage,
                    f"scholarly_interpretation.{item.get('language', '')}",
                    text,
                    item.get("author", ""),
                    source.get("title", ""),
                    source.get("url", ""),
                    source.get("citation", ""),
                    item.get("language", ""),
                )

    return tuple(records)


def export_records(books_dir: Path, output_path: Path, publishable_only: bool = False) -> int:
    records = build_records(books_dir, publishable_only)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "records": [
            {
                "passage_id": record.passage_id,
                "field": record.field,
                "text": record.text,
                "author": record.author,
                "source_title": record.source_title,
                "source_url": record.source_url,
                "citation": record.citation,
            }
            for record in records
        ],
    }
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return len(records)


def build_index(books_dir: Path) -> SearchIndex:
    return build_tfidf_index(build_records(books_dir))


def build_tfidf_index(records: tuple[TextRecord, ...]) -> SearchIndex:
    token_counts = [Counter(tokenize(record.text)) for record in records]
    document_frequency = Counter(
        term for counts in token_counts for term in counts
    )
    record_count = len(records)
    idf = {
        term: math.log((1 + record_count) / (1 + frequency)) + 1
        for term, frequency in document_frequency.items()
    }
    vectors = tuple(_unit_vector(counts, idf) for counts in token_counts)
    return SearchIndex(tuple(records), idf, vectors)


def tfidf_query(index: SearchIndex, query: str) -> dict[str, float]:
    return _unit_vector(Counter(tokenize(query)), index.idf)


def search(index: SearchIndex, query: str, limit: int = 5) -> list[SearchResult]:
    return rank_passages(index.records, index.vectors, tfidf_query(index, query), limit)


def evidence_scores(weights, query_vector):
    for vector in weights:
        yield sum(query_weight * vector.get(term, 0) for term, query_weight in query_vector.items())


def rank_passages(
    records: tuple[TextRecord, ...],
    weights: tuple[dict[str, float], ...],
    query_vector: dict[str, float],
    limit: int,
) -> list[SearchResult]:
    if limit < 1:
        raise ValueError("limit must be positive")

    if not query_vector:
        return []

    best_by_passage = {}
    for record, score in zip(records, evidence_scores(weights, query_vector), strict=True):
        if score <= 0:
            continue
        current = best_by_passage.get(record.passage_id)
        if current is None or score > current.score:
            best_by_passage[record.passage_id] = SearchResult(record.passage_id, score, record)

    return sorted(
        best_by_passage.values(),
        key=lambda result: (-result.score, result.passage_id),
    )[:limit]


def evaluate(index: SearchIndex, cases: list[dict]) -> dict:
    per_query = []
    for case in cases:
        relevant = set(case["relevant_passage_ids"])
        results = search(index, case["query"], limit=max(1, len(index.records)))
        first_rank = next(
            (rank for rank, result in enumerate(results, start=1) if result.passage_id in relevant),
            None,
        )
        per_query.append({
            "query": case["query"],
            "language": case["language"],
            "first_relevant_rank": first_rank,
        })

    query_count = len(per_query)
    reciprocal_ranks = [
        1 / item["first_relevant_rank"]
        for item in per_query
        if item["first_relevant_rank"] is not None
    ]
    hits = sum(
        item["first_relevant_rank"] is not None
        and item["first_relevant_rank"] <= 5
        for item in per_query
    )
    return {
        "query_count": query_count,
        "hit_at_5": hits / query_count if query_count else 0.0,
        "mrr": sum(reciprocal_ranks) / query_count if query_count else 0.0,
        "per_query": per_query,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--query", help="English or Traditional Chinese query")
    mode.add_argument("--evaluate", action="store_true", help="evaluate the reviewed query set")
    mode.add_argument("--export-records", type=Path, metavar="PATH", help="write text-only JSON search records")
    parser.add_argument("--limit", type=int, default=5, help="maximum passages to show")
    parser.add_argument(
        "--publishable-only",
        action="store_true",
        help="exclude translations and scholarly notes without cleared rights (export only)",
    )
    args = parser.parse_args(argv)
    if args.limit < 1:
        parser.error("--limit must be positive")
    if args.publishable_only and args.export_records is None:
        parser.error("--publishable-only requires --export-records")

    try:
        if args.export_records is not None:
            count = export_records(BOOKS_DIR, args.export_records, args.publishable_only)
            print(f"Exported {count} search records to {args.export_records}")
            return 0
        index = build_index(BOOKS_DIR)
    except (FileNotFoundError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    if args.evaluate:
        print(json.dumps(evaluate(index, load_json(EVALUATION_PATH)), ensure_ascii=False, indent=2))
        return 0

    results = search(index, args.query, args.limit)
    if not results:
        print("No matching passages.")
        return 0

    for rank, result in enumerate(results, start=1):
        evidence = result.evidence
        print(f"{rank}. {result.passage_id}  score={result.score:.4f}  [{evidence.field}]")
        print(f"   {evidence.author} — {evidence.citation}")
        print(f"   {evidence.text}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
