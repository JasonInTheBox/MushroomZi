"""Compare live answers with and without the approved notes, through the private answer route."""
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


def cases():
    """Yield suite, id, language, question, target passages and the clause a correct quote must contain."""
    for item in json.loads(Path("evaluations/approved-answers.json").read_bytes()):
        targets = item.get("targets", [])
        yield "sampled" if targets else "unanswerable", item["id"], item["language"], item["question"], targets, None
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
            for policy in ("without", "with")}}


def main():
    from fastapi.testclient import TestClient
    import retrieval_api

    token = secrets.token_hex()
    os.environ["MUSHROOM_ZI_API_TOKEN"] = token
    # The baseline must not pick up an operator's own setting.
    os.environ.pop("MUSHROOM_ZI_ANNOTATIONS_PATH", None)
    retrieval_api.load_encoder = functools.lru_cache(None)(retrieval_api.load_encoder)
    apps = {"without": retrieval_api.create_app(), "with": retrieval_api.create_app(PILOT)}
    clients = {name: TestClient(app, headers={"Authorization": f"Bearer {token}"}) for name, app in apps.items()}
    traces = {name: [] for name in apps}
    for name, app in apps.items():
        app.state.on_trace = traces[name].append
        clients[name].get("/readyz").raise_for_status()
    rows = []
    for suite, key, language, question, targets, support in cases():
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
