"""Offline only. Compare automatic retrieval and replay the same answers with source checks."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
from statistics import median
from time import perf_counter

from benchmark_annotations import load_pilot, pilot_retriever
from retrieval_api import build_retriever
from search_analects import BOOKS_DIR


# Experimental bilingual concepts. Only the original can satisfy a source requirement.
CONCEPTS = [
    (("晝寢", "daytime sleep", "slept during the day", "sleeping during the day"), ("晝寢",)),
    (("為師", "qualify as a teacher", "qualified to teach", "become a teacher"), ("為師", "師者")),
]


def evidence_matches(question, original, pilot):
    question = question.replace("爲", "為")
    original = original.replace("爲", "為")

    def mentions(alias):
        if alias.isascii():
            return re.search(r"\b" + re.escape(alias) + r"\b", question, re.I)
        return alias in question

    for person, aliases in pilot.people.items():
        # 子 is ambiguous, and the narrative often leaves the Master implicit.
        if person in {"confucius", "disciples"}:
            continue
        if any(map(mentions, aliases)) and not any(alias in original for alias in aliases):
            return False
    return all(not any(map(mentions, terms)) or any(word in original for word in required)
               for terms, required in CONCEPTS)


def originals():
    return {p["id"]: p["original"]["text"] for path in BOOKS_DIR.glob("book-*.json")
            for p in json.loads(path.read_bytes())["passages"]}


def holdout():
    for pair in json.loads(Path("evaluations/evidence-holdout.json").read_bytes()):
        for lang in ("en", "zh"):
            yield dict(id=f"{pair['id']}-{lang}", language=lang, question=pair[lang],
                       target=pair["passageId"], support=pair["support"])


def cases(suite):
    if suite == "holdout":
        yield from holdout()
    else:
        for pair in json.loads(Path(f"evaluations/{suite}.json").read_bytes()):
            yield pair | {"target": pair["direct"]["passageId"], "support": None}


def main():
    from fastapi.testclient import TestClient
    from mushroom_api import create_app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--policy", choices=("baseline", "annotated"))
    args = parser.parse_args()
    pilot = load_pilot()
    source = originals()
    token = secrets.token_hex()
    os.environ["MUSHROOM_ZI_API_TOKEN"] = token
    app = create_app(retrieve=lambda _: app.state.ids)
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        client.get("/readyz").raise_for_status()
        traces = []
        app.state.on_trace = traces.append
        for policy in ([args.policy] if args.policy else ("baseline", "annotated")):
            retrieve = build_retriever() if policy == "baseline" else pilot_retriever(pilot)
            retrieve("learning")
            for suite in (("holdout",) if args.holdout else ("grounding-matched", "grounding-pairs", "exchanges")):
                rows = []
                for pair in cases(suite):
                    question = pair["question"]
                    target = pair["target"]
                    start = perf_counter()
                    app.state.ids = retrieve(question)
                    response = client.post("/v1/answers", json={"question": question, "locale": pair["language"]})
                    response.raise_for_status()
                    answer = response.json()
                    pid = answer["citations"][0]["passageId"] if answer["status"] == "answered" else None
                    elapsed = perf_counter() - start
                    check = perf_counter()
                    blocked = bool(policy == "annotated" and pid and not evidence_matches(question, source[pid], pilot))
                    row = dict(case=pair["id"], policy=policy, candidates=app.state.ids, citation=pid,
                               target=target, reason=traces[-1].get("validationReason"),
                               top3=target in app.state.ids, correct=bool(target and pid == target), blocked=blocked,
                               supported=bool(pid and target == pid and pair["support"]
                                              and pair["support"] in answer["citations"][0]["quote"]),
                               seconds=elapsed, checkSeconds=perf_counter() - check)
                    rows.append(row)
                    print(json.dumps(row), flush=True)
                for checked in ([False, True] if policy == "annotated" else [False]):
                    accepted = [r for r in rows if r["citation"] and not (checked and r["blocked"])]
                    correct = sum(r["correct"] for r in accepted)
                    print(json.dumps(dict(suite=suite, policy=policy, checked=checked, total=len(rows),
                                          answerable=sum(bool(r["target"]) for r in rows),
                                          falseAccepts=sum(not r["target"] for r in accepted),
                                          withSupport=sum(r["supported"] for r in accepted) if args.holdout else None,
                                          top3=sum(r["top3"] for r in rows), correct=correct,
                                          wrong=len(accepted) - correct, refused=len(rows) - len(accepted),
                                          medianSeconds=median(r["seconds"] + (r["checkSeconds"] if checked else 0)
                                                               for r in rows))), flush=True)
            del retrieve


if __name__ == "__main__":
    main()
