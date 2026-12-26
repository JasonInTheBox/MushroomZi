"""Compare live answers with and without the approved notes or Legge's translation, through the private answer route."""
import argparse
import functools
import json
import os
from pathlib import Path
import secrets
from statistics import median
from time import perf_counter

from answer_evaluation import target_passage
from benchmark_evidence import holdout
from passage_annotations import PILOT


def written(name):
    for item in json.loads(Path(f"evaluations/{name}.json").read_bytes()):
        targets = item.get("targets", [])
        yield "sampled" if targets else "unanswerable", item["id"], item["language"], item["question"], targets, None


def cases():
    """Yield suite, id, language, question, target passages and the clause a correct quote must contain."""
    yield from written("approved-answers")
    for name in ("open-inference", "adaptive-retrieval"):
        for item in json.loads(Path(f"evaluations/{name}.json").read_bytes()):
            target = target_passage(item)
            yield (name if target else "unanswerable", item["id"], item["language"], item["question"],
                   [target] if target else [], item.get("support"))
    for item in holdout():
        yield ("holdout" if item["target"] else "unanswerable", item["id"], item["language"], item["question"],
               [item["target"]] if item["target"] else [], item["support"])


def outcome(answer, targets, support):
    """Classify one response. A right passage without the required clause counts as wrong."""
    if answer["status"] != "answered":
        return "refused"
    citation = answer["citations"][0]
    right = citation["passageId"] in targets and (not support or support in citation["quote"])
    return "right" if right else "wrong"


def summarize(rows):
    for suite in dict.fromkeys(row["suite"] for row in rows):
        group = [row for row in rows if row["suite"] == suite]
        yield {"suite": suite, "questions": len(group), **{
            policy: {**{kind: sum(row[policy]["outcome"] == kind for row in group)
                        for kind in ("right", "wrong", "refused")},
                     "medianSeconds": round(median(row[policy]["seconds"] for row in group), 2)}
            for policy in ("without", "with", "now") if policy in group[0]}}


def main():
    from fastapi.testclient import TestClient
    from mushroom_api import inference, load_translations
    import retrieval_api

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--translations", action="store_true",
                        help="compare drafting without and with Legge's English, on its own questions")
    parser.add_argument("--notes", action="store_true", help="with --translations, search with the notes in both runs")
    parser.add_argument("--questions", help="answer evaluations/NAME.json once with the default settings")
    args = parser.parse_args()
    if args.notes and not args.translations:
        parser.error("--notes needs --translations")
    token = secrets.token_hex()
    os.environ["MUSHROOM_ZI_API_TOKEN"] = token
    retrieval_api.load_encoder = functools.lru_cache(None)(retrieval_api.load_encoder)
    if args.questions:
        apps = {"now": retrieval_api.create_app()}
    elif args.translations:
        notes = PILOT if args.notes else "off"
        apps = {name: retrieval_api.create_app(notes) for name in ("without", "with")}
        english = load_translations()
        apps["without"].state.generate = lambda question, texts, _: inference.generate(question, texts)
        # The app only passes Legge with the notes, so pass it here to measure it alone as well.
        apps["with"].state.generate = lambda question, texts, _: inference.generate(
            question, texts, {pid: english[pid] for pid in texts})
    else:
        apps = {"without": retrieval_api.create_app("off"), "with": retrieval_api.create_app(PILOT)}
    clients = {name: TestClient(app, headers={"Authorization": f"Bearer {token}"}) for name, app in apps.items()}
    traces = {name: [] for name in apps}
    for name, app in apps.items():
        app.state.on_trace = traces[name].append
        clients[name].get("/readyz").raise_for_status()
    rows = []
    for suite, key, language, question, targets, support in (
            written(args.questions or "translated-drafts") if args.questions or args.translations else cases()):
        row = dict(suite=suite, case=key, question=question, targets=targets)
        for name, client in clients.items():
            start = perf_counter()
            payload = {"question": question, "locale": language}
            response = client.post("/v1/answers", json=payload)
            if response.status_code == 503:  # One dropped tunnel request should not end a long run.
                response = client.post("/v1/answers", json=payload)
            response.raise_for_status()
            answer = response.json()
            row[name] = dict(outcome=outcome(answer, targets, support), seconds=round(perf_counter() - start, 2),
                             reason=traces[name][-1].get("validationReason"),
                             citation=next((c["passageId"] for c in answer["citations"]), None),
                             text=answer["sections"][0]["text"])
        print(json.dumps(row, ensure_ascii=False), flush=True)
        rows.append(row)
    for line in summarize(rows):
        print(json.dumps(line))


if __name__ == "__main__":
    main()
