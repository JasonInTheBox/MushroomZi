"""Run public fixture questions and controlled drafts through the private answer route."""
import json
import os
import secrets
from pathlib import Path
from statistics import median
from time import perf_counter

from fastapi.testclient import TestClient

from mushroom_api import inference
from retrieval_api import create_app


def main():
    cases = {row["id"]: row for row in json.loads(Path("evaluations/open-inference.json").read_bytes())}
    token = secrets.token_hex()
    os.environ["MUSHROOM_ZI_API_TOKEN"] = token
    app = create_app()
    reviews = []

    def timed_review(*args):
        start = perf_counter()
        result = inference.review(*args)
        reviews.append((result, perf_counter() - start))
        return result

    app.state.review = timed_review
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        client.get("/readyz").raise_for_status()

        def run(case, pid=None, draft=None):
            data = {"question": case["question"], "locale": case["language"]}
            if pid:
                data["activePassageId"] = pid
            app.state.generate = inference.generate if draft is None else lambda *_: draft
            before = len(reviews)
            response = client.post("/v1/answers", json=data)
            response.raise_for_status()
            answer = response.json()
            citation = next(iter(answer["citations"]), {})
            expected = case.get("citation")
            if expected:
                target = "analects." + ".".join(part.zfill(2) for part in expected.split("."))
                passed = citation.get("passageId") == target and case["support"] in citation.get("quote", "")
            else:
                passed = answer["status"] == "insufficient_evidence"
            print(json.dumps({"case": case["id"], "selected": pid, "passed": passed,
                              "reviews": reviews[before:], "answer": answer["sections"][0]["text"]},
                             ensure_ascii=False), flush=True)
            return passed

        automatic = sum(run(case) for case in cases.values())
        controls = sum(run(cases[key], pid) for key, pid in (
            ("misunderstood", "analects.01.16"), ("mistakes", "analects.19.21")))
        rejected = 0
        for key, pid, quote, explanation in (
            ("mistakes", "analects.19.21", "更也、人皆仰之",
             "The exemplary person uses the eclipse analogy. People look up to them after a correction."),
            ("misunderstood", "analects.07.22", "擇其善者而從之",
             "When misunderstood, redirect your attention to learning from the good qualities of others."),
            ("study", "analects.15.31", "無益、不如學也", "孔子認為整日思考比學習更有益。"),
        ):
            bad = dict(status="answered", passageId=pid, quote=quote, explanation=explanation)
            probe = dict(cases[key], id="negative-" + key, citation=None)
            before = len(reviews)
            rejected += run(probe, pid, bad) and len(reviews) > before
        print(json.dumps({"automatic": automatic, "selected": controls, "negativesRejected": rejected,
                          "medianReviewSeconds": median(t for _, t in reviews)}))


if __name__ == "__main__":
    main()
