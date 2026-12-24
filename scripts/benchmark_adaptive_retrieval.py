"""Paired offline comparison of one candidate, three, and one bounded fallback."""
import json
import os
from pathlib import Path
import secrets
from statistics import median
from time import perf_counter

from answer_evaluation import answer_matches, target_passage


def adaptive(first, wider):
    if first["status"] == "answered":
        return first
    if first["status"] != "insufficient_evidence":
        raise ValueError("unexpected response status")
    return wider()


def compare(client, retrieve, cases):
    rows = []
    for case in cases:
        payload = {"question": case["question"], "locale": case["language"]}
        start = perf_counter()
        ids = retrieve(payload["question"])
        retrieval = perf_counter() - start
        results = {}
        for depth in (1, 3):
            client.app.state.shortlist = ids[:depth]
            start = perf_counter()
            response = client.post("/v1/answers", json=payload)
            response.raise_for_status()
            answer = response.json()
            citation = next(iter(answer["citations"]), {})
            results[depth] = dict(status=answer["status"], passageId=citation.get("passageId"),
                                  quote=citation.get("quote", ""), seconds=perf_counter() - start)

        # Reuse both fixed runs, so policy comparisons cannot differ due to resampling.
        first, three = results[1], results[3]
        chosen = adaptive(first, lambda: three)
        retry = chosen is three
        row = dict(case=case["id"], candidates=ids, retry=retry, supported=bool(case.get("citation")),
                   target=target_passage(case))
        for policy, result in (("one", first), ("three", three), ("adaptive", chosen)):
            seconds = retrieval + result["seconds"]
            if policy == "adaptive" and retry:
                seconds += first["seconds"]
            row[policy] = dict(passed=answer_matches(case, result), status=result["status"],
                               citation=result["passageId"], seconds=round(seconds, 3))
        print(json.dumps(row), flush=True)
        rows.append(row)
    return rows


def summarize(rows):
    return {policy: {
        "attempts": len(rows) + (sum(row["retry"] for row in rows) if policy == "adaptive" else 0),
        "correct": sum(row[policy]["passed"] for row in rows),
        "falseAcceptances": sum(not row["supported"] and not row[policy]["passed"] for row in rows),
        "wrongCitations": sum(row["supported"] and row[policy]["status"] == "answered"
                              and row[policy]["citation"] != row["target"] for row in rows),
        "missingSupport": sum(row["supported"] and row[policy]["status"] == "answered"
                              and row[policy]["citation"] == row["target"] and not row[policy]["passed"]
                              for row in rows),
        "medianSeconds": round(median(row[policy]["seconds"] for row in rows), 2),
        "totalSeconds": round(sum(row[policy]["seconds"] for row in rows), 2),
    } for policy in ("one", "three", "adaptive")}


def main():
    from fastapi.testclient import TestClient
    from benchmark_annotations import load_pilot, original_pilot, pilot_retriever
    from mushroom_api import create_app

    token = secrets.token_hex()
    os.environ["MUSHROOM_ZI_API_TOKEN"] = token
    app = create_app(retrieve=lambda _: app.state.shortlist)
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        client.get("/readyz").raise_for_status()
        retrieve = pilot_retriever(original_pilot(load_pilot()))
        retrieve("learning")
        all_rows = []
        for name in ("open-inference", "adaptive-retrieval"):
            cases = json.loads(Path(f"evaluations/{name}.json").read_bytes())
            rows = compare(client, retrieve, cases)
            print(json.dumps({name: summarize(rows)}), flush=True)
            all_rows.extend(rows)
        print(json.dumps({"combined": summarize(all_rows), "fallbacks": sum(r["retry"] for r in all_rows)}))


if __name__ == "__main__":
    main()
