"""Offline comparison only. Draft records never enter the reader or answer evidence."""
import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from benchmark_search import FIXTURE, bm25_query, build_bm25_index
from benchmark_semantic_search import fused_candidates, group_candidates, top_evidence
from passage_annotations import load_pilot
from retrieval_api import dense_scorer
from search_analects import BOOKS_DIR, TextRecord, build_records, evidence_scores

INDEPENDENT_FIXTURE = Path("evaluations/retrieval-independent.json")


def original_pilot(pilot):
    """Keep the membership used to label the independent and adaptive fixtures (917db69)."""
    ids = """01.01 01.16 02.03 02.11 02.15 04.14 04.15 04.17 05.10 06.30
             07.16 07.22 12.01 12.07 12.22 13.23 15.24 15.31 16.04 19.21""".split()
    rows = {p.passage_id: p for p in pilot.passages}
    return pilot.model_copy(update={"passages": [rows[f"analects.{pid}"] for pid in ids]})


def _field_records(pilot, field_name):
    rows = {p.passage_id: p for p in pilot.passages}
    extra = []
    for pid, p in rows.items():
        if field_name in {"teaching", "application", "question"} and not getattr(p, field_name):
            continue
        if field_name == "themes":
            fields = [theme.replace("-", " ") for theme in p.themes]
        elif field_name == "teaching":
            fields = [p.teaching.en, p.teaching.zh]
        elif field_name == "application":
            fields = [p.application.en, p.application.zh]
        elif field_name == "question":
            fields = [p.question.en, p.question.zh]
        elif field_name == "participants":
            participants = dict.fromkeys(
                person for turn in p.turns for person in (turn.speaker, turn.addressee) if person and person != "unresolved"
            )
            fields = [alias for person in participants for alias in pilot.people[person]]
        elif field_name == "related":
            fields = [rows[other].themes[0].replace("-", " ") for other in p.related if other in rows]
        else:
            raise ValueError(f"Unknown annotation field: {field_name}")
        if fields:
            extra.append(TextRecord(
                passage_id=pid,
                field="draft." + field_name,
                text=" ".join(fields),
                author="AI draft",
                source_title="",
                source_url="",
                citation="",
            ))
    return tuple(extra)


def independent_variants(records, pilot):
    """Yield baseline, each single annotation field in isolation, and all fields combined."""
    rows = {p.passage_id: p for p in pilot.passages}
    if not rows.keys() <= {record.passage_id for record in records}:
        raise ValueError("Pilot references an ineligible passage")
    yield "baseline", records
    all_extra = []
    for field_name in ("themes", "teaching", "application", "question", "participants", "related"):
        extra = _field_records(pilot, field_name)
        all_extra.extend(extra)
        yield f"only.{field_name}", records + extra
    yield "all", records + tuple(all_extra)


def variants(records, pilot):
    yield "baseline", records
    rows = {p.passage_id: p for p in pilot.passages}
    if not rows.keys() <= {record.passage_id for record in records}:
        raise ValueError("Pilot references an ineligible passage")
    for stage in ("themes", "teaching", "questions", "relationships", "focus"):
        extra = []
        for pid, p in rows.items():
            if stage == "themes":
                fields = [theme.replace("-", " ") for theme in p.themes]
            elif stage == "teaching":
                if not p.teaching:
                    continue
                fields = [p.teaching.en, p.teaching.zh]
            elif stage == "questions":
                fields = [text for pair in (p.question, p.application) if pair for text in (pair.en, pair.zh)]
                if not fields:
                    continue
            elif stage == "focus":
                if not p.focus:
                    continue
                fields = [p.focus.event.en, p.focus.event.zh, *pilot.people.get(p.focus.subject, [])]
            else:
                participants = dict.fromkeys(person for turn in p.turns
                                             for person in (turn.speaker, turn.addressee) if person and person != "unresolved")
                fields = [alias for person in participants for alias in pilot.people[person]]
                fields += [rows[other].themes[0].replace("-", " ") for other in p.related if other in rows]
            extra.append(TextRecord(
                passage_id=pid,
                field="draft." + stage,
                text=" ".join(fields),
                author="AI draft",
                source_title="",
                source_url="",
                citation="",
            ))
        records += tuple(extra)
        yield stage, records


def cases():
    for item in json.loads(Path("evaluations/open-inference.json").read_bytes()):
        if item["answer"] == "supported":
            pid = "analects." + ".".join(part.zfill(2) for part in item["citation"].split("."))
            yield "open", item["id"], item["question"], [pid], None
    for item in json.loads(Path("evaluations/grounding-matched.json").read_bytes()):
        yield "matched", item["id"], item["question"], [item["direct"]["passageId"]], item["related"]["passageId"]
    for i, item in enumerate(json.loads(FIXTURE.read_bytes())["held_out"]):
        yield "search", str(i), item["query"], item["relevant_passage_ids"], None


def metrics(ranks):
    return {**{f"hit@{k}": sum(r is not None and r <= k for r in ranks) for k in (1, 3, 5)},
            "queries": len(ranks), "mrr": round(sum(1 / r for r in ranks if r) / len(ranks), 4)}


def ranked(records, index, query, scores):
    lexical = evidence_scores(index.weights, bm25_query(index, query))
    rankings = [top_evidence(lexical, lexical=True), top_evidence(scores[:len(records)])]
    pool = fused_candidates(records, rankings)
    return group_candidates(pool, max(1, len(pool)))


def pilot_retriever(pilot, make_dense=dense_scorer, *, depth=3):
    base = build_records(BOOKS_DIR, publishable_only=True)
    _, records = list(variants(base, pilot))[-1]
    index = build_bm25_index(records, k1=1.2, b=0.25)
    dense = make_dense([r.text for r in records])

    def retrieve(query):
        # Only IDs cross into the answer API. It resolves the original text independently.
        return [hit.passage_id for hit in ranked(records, index, query, dense(query))[:depth]]

    return retrieve


def benchmark(pilot, make_dense=dense_scorer):
    base = build_records(BOOKS_DIR, publishable_only=True)
    indexes = {name: (records, build_bm25_index(records, k1=1.2, b=0.25))
               for name, records in variants(base, pilot)}
    # Each stage appends records. Reuse one query encoding and slice before top-k selection.
    all_records = list(indexes.values())[-1][0]
    dense = make_dense([r.text for r in all_records])
    # Warm up the encoder before collecting per-query latency measurements.
    dense("learning")
    times = {name: [] for name in indexes}
    rows = []
    for suite, key, query, targets, related in cases():
        start = perf_counter()
        scores = dense(query)
        shared = perf_counter() - start
        row = dict(suite=suite, case=key, targets=targets)
        if related:
            row["related"] = {"passageId": related}
        for name, (records, index) in indexes.items():
            start = perf_counter()
            hits = ranked(records, index, query, scores)
            times[name].append(shared + perf_counter() - start)
            row[name] = next((i for i, hit in enumerate(hits, 1) if hit.passage_id in targets), None)
            if related:
                row["related"][name] = next((i for i, hit in enumerate(hits, 1)
                                             if hit.passage_id == related), None)
        rows.append(row)
    summary = {}
    for name in indexes:
        summary[name] = {suite: metrics([r[name] for r in rows if r["suite"] == suite])
                         for suite in ("open", "matched", "search")}
        # Only the direct (grade 2) and related (grade 1) passages have labels.
        pairs = [(r[name], r["related"][name]) for r in rows if "related" in r]
        summary[name]["matched"]["directAhead"] = sum(
            direct is not None and (other is None or direct < other) for direct, other in pairs
        )
        summary[name]["medianMs"] = round(1000 * median(times[name]), 2)
    return {"summary": summary, "ranks": rows}


def adaptive_ranked(base_records, base_index, extra_records, extra_index, query, base_scores, extra_scores, *,
                    draft_weight=0.35):
    """Score authoritative records first, then add down-weighted draft scores so partial coverage avoids crowding."""
    base_hits = ranked(base_records, base_index, query, base_scores)
    extra_hits = ranked(extra_records, extra_index, query, extra_scores)
    combined = {hit.passage_id: hit.score for hit in base_hits}
    sample = {hit.passage_id: hit for hit in base_hits}
    for hit in extra_hits:
        combined[hit.passage_id] = combined.get(hit.passage_id, 0.0) + draft_weight * hit.score
        sample.setdefault(hit.passage_id, hit)
    ordered = sorted(combined.items(), key=lambda item: (-item[1], item[0]))
    return [sample[pid] for pid, _ in ordered]


def benchmark_independent(pilot, make_dense=dense_scorer, fixture_path=INDEPENDENT_FIXTURE):
    """Measure each annotation field independently on unseen annotated and unannotated bilingual queries."""
    if fixture_path == INDEPENDENT_FIXTURE:
        pilot = original_pilot(pilot)
    base = build_records(BOOKS_DIR, publishable_only=True)
    variant_list = list(independent_variants(base, pilot))
    indexes = {name: (records, build_bm25_index(records, k1=1.2, b=0.25)) for name, records in variant_list}
    teaching_only = _field_records(pilot, "teaching")
    teaching_index = build_bm25_index(teaching_only, k1=1.2, b=0.25)

    # Build a single deduplicated text pool so every variant reuses one query encoding per case.
    all_records = list(base)
    offsets = {}
    teaching_offset = None
    for name, (records, _) in indexes.items():
        if name == "baseline":
            offsets[name] = list(range(len(base)))
        elif name == "all":
            offsets[name] = list(range(len(all_records)))
        else:
            start = len(all_records)
            extra = records[len(base):]
            all_records.extend(extra)
            if name == "only.teaching":
                teaching_offset = list(range(start, start + len(extra)))
            offsets[name] = list(range(len(base))) + list(range(start, start + len(extra)))
    offsets["all"] = list(range(len(all_records)))

    dense = make_dense([r.text for r in all_records])
    # Warm up the encoder before collecting per-query latency measurements.
    dense("learning")

    eval_cases = json.loads(fixture_path.read_bytes())
    rows = []
    names = [*indexes.keys(), "adaptive.teaching"]
    times = {name: [] for name in names}
    base_records, base_index = indexes["baseline"]
    for item in eval_cases:
        start = perf_counter()
        full_scores = dense(item["query"])
        shared = perf_counter() - start
        row = {
            "id": item["id"],
            "slice": item["slice"],
            "language": item["language"],
            "targets": item["relevantPassageIds"],
        }
        for name, (records, index) in indexes.items():
            t0 = perf_counter()
            sub_scores = [full_scores[i] for i in offsets[name]]
            hits = ranked(records, index, item["query"], sub_scores)
            times[name].append(shared + perf_counter() - t0)
            row[name] = next((i for i, hit in enumerate(hits, 1) if hit.passage_id in item["relevantPassageIds"]), None)
        t0 = perf_counter()
        base_scores = [full_scores[i] for i in offsets["baseline"]]
        extra_scores = [full_scores[i] for i in teaching_offset]
        ahits = adaptive_ranked(
            base_records, base_index, teaching_only, teaching_index, item["query"], base_scores, extra_scores
        )
        times["adaptive.teaching"].append(shared + perf_counter() - t0)
        row["adaptive.teaching"] = next(
            (i for i, hit in enumerate(ahits, 1) if hit.passage_id in item["relevantPassageIds"]), None
        )
        rows.append(row)

    summary = {}
    for name in names:
        annotated_ranks = [r[name] for r in rows if r["slice"] == "annotated"]
        unannotated_ranks = [r[name] for r in rows if r["slice"] == "unannotated"]
        regressions = sum(
            (r["baseline"] is not None and (r[name] is None or r[name] > r["baseline"]))
            for r in rows
            if r["slice"] == "unannotated"
        )
        summary[name] = {
            "annotated": metrics(annotated_ranks),
            "unannotated": {**metrics(unannotated_ranks), "regressionsVsBaseline": regressions},
            "medianMs": round(1000 * median(times[name]), 2),
        }
    return {"summary": summary, "ranks": rows}


def main():
    parser = argparse.ArgumentParser(description="Benchmark Phase 9A draft annotations offline.")
    parser.add_argument(
        "--independent",
        action="store_true",
        help="Run independent per-field ablation on evaluations/retrieval-independent.json.",
    )
    args = parser.parse_args()
    pilot = load_pilot()
    result = benchmark_independent(pilot) if args.independent else benchmark(pilot)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
