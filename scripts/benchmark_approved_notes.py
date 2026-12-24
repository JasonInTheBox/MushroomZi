"""Compare the assistant's search with and without the approved notes. Offline, no language model."""
import argparse
import json
from pathlib import Path
import tempfile

from answer_evaluation import target_passage
from benchmark_annotations import cases, metrics
from benchmark_evidence import holdout
from benchmark_semantic_search import group_candidates
from passage_annotations import PILOT, content_sha256
from retrieval_api import build_candidates


def approve_drafts(source, target):
    """Write a throwaway copy with drafts approved, so a rewrite can be measured before its review."""
    data = json.loads(source.read_bytes())
    for row in data["passages"]:
        if row["reviewStatus"] == "draft":
            row.update(reviewStatus="approved", reviewedBy="benchmark", reviewedAt="benchmark",
                       approvedSha256=content_sha256(row))
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def questions():
    # Written by gemma2 from the passages alone and not read before the rewritten notes were measured.
    for suite, name in (("book10", "book-10-notes"), ("plain", "plain-notes")):
        for item in json.loads(Path(f"evaluations/{name}.json").read_bytes()):
            yield suite, item["id"], item["query"], item["relevantPassageIds"]
    for item in json.loads(Path("evaluations/approved-notes.json").read_bytes()):
        yield "fresh", item["id"], item["query"], item["relevantPassageIds"]
    # The notes may have been written with these earlier questions in view.
    for suite, key, query, targets, _ in cases():
        yield suite, key, query, targets
    for item in json.loads(Path("evaluations/retrieval-independent.json").read_bytes()):
        yield "independent", item["id"], item["query"], item["relevantPassageIds"]
    for item in json.loads(Path("evaluations/adaptive-retrieval.json").read_bytes()):
        if target_passage(item):
            yield "adaptive", item["id"], item["question"], [target_passage(item)]
    for item in holdout():
        if item["target"]:
            yield "holdout", item["id"], item["question"], [item["target"]]


def compare(rankers, rows):
    """Rank of the first relevant passage under each policy."""
    results = []
    for suite, key, query, targets in rows:
        row = dict(suite=suite, case=key, targets=targets)
        for name, candidates in rankers.items():
            pool = candidates(query)
            hits = [hit.passage_id for hit in group_candidates(pool, max(1, len(pool)))]
            row[name] = next((i for i, pid in enumerate(hits, 1) if pid in targets), None)
            row[name + "Top"] = hits[:3]
        results.append(row)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", type=Path, default=PILOT, help="Annotations file, such as an earlier version.")
    parser.add_argument("--drafts", action="store_true", help="Measure drafts as if they were approved.")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        notes = args.notes
        if args.drafts:
            notes = Path(folder) / "notes.json"
            approve_drafts(args.notes, notes)
        rankers = {"without": build_candidates(), "with": build_candidates(annotations_path=notes)}
    rows = compare(rankers, questions())
    for row in rows:
        print(json.dumps(row, ensure_ascii=False))
    for suite in dict.fromkeys(row["suite"] for row in rows):
        group = [row for row in rows if row["suite"] == suite]
        inside = [[row[name] is not None and row[name] <= 3 for name in rankers] for row in group]
        print(json.dumps({"suite": suite, **{name: metrics([row[name] for row in group]) for name in rankers},
                          "gainedTop3": sum(new and not old for old, new in inside),
                          "lostTop3": sum(old and not new for old, new in inside)}))


if __name__ == "__main__":
    main()
