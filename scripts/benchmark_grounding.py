"""Run public fixture questions and controlled drafts through the private answer route."""
import argparse
import json
import os
import secrets
from pathlib import Path
from statistics import median
from time import perf_counter

from fastapi.testclient import TestClient
from pydantic import ValidationError

from answer_evaluation import answer_matches
from mushroom_api import inference
from retrieval_api import create_app

PAIRS_PATH = Path("evaluations/grounding-pairs.json")


MATCHED_PATH = Path("evaluations/grounding-matched.json")
SPEAKERS_PATH = Path("evaluations/speaker-subject.json")
COVERAGE_CHECK = """For each requested fact, comparison or definition, check whether the original
and the answer both supply it. For a named exchange check who asked and who answered.
Set relevant=false if any requested part is missing, even if the answer is true of another
exchange or shares the key term. A modern example may be an application of the supported idea."""


def pair_counts(details):
    direct = [row for row in details if row["expected"] == "answered"]
    related = [row for row in details if row["expected"] == "insufficient_evidence"]
    return {
        "directAccepted": sum(row["passed"] for row in direct),
        "falseRejections": sum(not row["passed"] for row in direct),
        "relatedRejected": sum(row["passed"] for row in related),
        "falseAcceptances": sum(not row["passed"] for row in related),
        "totalPairs": len(direct),
        "invalidReviews": sum(not row["validReview"] for row in details),
    }


def score_grounding_pairs(client, pairs, reviews):
    """Evaluate paired direct/related drafts and track false acceptance and false rejection separately."""
    details = []

    for pair in pairs:
        for role, expect_answered in (("direct", True), ("related", False)):
            candidate = pair[role]
            draft = {
                "status": "answered",
                "passageId": candidate["passageId"],
                "quote": candidate["quote"],
                "explanation": candidate["explanation"],
            }
            client.app.state.generate = lambda *_args, d=draft: d
            before = len(reviews)
            response = client.post(
                "/v1/answers",
                json={
                    "question": pair["question"],
                    "locale": pair["language"],
                    "activePassageId": candidate["passageId"],
                },
            )
            response.raise_for_status()
            answer = response.json()
            answered = answer["status"] == "answered"
            # A safe refusal can also result from malformed model output.
            verdicts = reviews[before:]
            valid_review = len(verdicts) == 1
            speaker_rejected = False
            if valid_review:
                try:
                    verdict = inference.Review.model_validate(verdicts[0][0])
                    # After all three model checks pass, the speaker check is the remaining gate.
                    speaker_rejected = (not answered and verdict.relevant and verdict.claimsSupported
                                        and verdict.attributionCorrect)
                except ValidationError:
                    valid_review = False
            entry = {
                "case": f"{pair['id']}:{role}",
                "language": pair["language"],
                "passageId": candidate["passageId"],
                "expected": "answered" if expect_answered else "insufficient_evidence",
                "actual": answer["status"],
                "passed": answered == expect_answered,
                "validReview": valid_review,
                "speakerRejected": speaker_rejected,
                "reviews": verdicts,
            }
            details.append(entry)
    return {
        **pair_counts(details),
        "byLanguage": {
            lang: pair_counts([row for row in details if row["language"] == lang])
            for lang in sorted({pair["language"] for pair in pairs})
        },
        "details": details,
    }


def main():
    parser = argparse.ArgumentParser(description="Benchmark grounding review on development cases and bilingual pairs.")
    parser.add_argument("--pairs-only", action="store_true",
                        help="Run only the bilingual direct/related pairs (skip retrieval + open-inference).")
    fixture = parser.add_mutually_exclusive_group()
    fixture.add_argument("--matched", action="store_true", help="Use matched English and Chinese questions.")
    fixture.add_argument("--speakers", action="store_true", help="Use drafts that test subject versus speaker.")
    fixture.add_argument("--exchanges", action="store_true", help="Test new named exchanges.")
    fixture.add_argument("--details", action="store_true", help="Use drafts that add one invented detail.")
    parser.add_argument("--evidence-check", action="store_true",
                        help="Replay accepted fixed drafts against experimental source requirements.")
    parser.add_argument("--coverage-check", action="store_true", help="Test the experimental review instructions.")
    parser.add_argument("--with-legge", action="store_true",
                        help="Supply the reviewed Legge English translation alongside original for English reviews.")
    parser.add_argument("--review-reasoning", action="store_true",
                        help="Enable bounded chain-of-thought reasoning on the reviewer model.")
    parser.add_argument("--review-model", default=inference.MODEL,
                        help="Override the Ollama model used for the review pass.")
    parser.add_argument("--annotation-pilot", action="store_true", help="Use offline draft metadata for ranking only.")
    parser.add_argument("--pilot-depth", type=int, choices=(1, 2, 3), help="Passage count for the offline pilot.")
    args = parser.parse_args()
    if args.evidence_check and not args.pairs_only:
        parser.error("--evidence-check requires --pairs-only")
    if args.pilot_depth and not args.annotation_pilot:
        parser.error("--pilot-depth requires --annotation-pilot")
    if args.annotation_pilot and args.pairs_only:
        parser.error("the annotation pilot requires automatic retrieval")

    token = secrets.token_hex()
    os.environ["MUSHROOM_ZI_API_TOKEN"] = token
    if args.annotation_pilot:
        from benchmark_annotations import load_pilot, original_pilot, pilot_retriever
        from mushroom_api import create_app as create_pilot_app
        app = create_pilot_app(retrieve=pilot_retriever(original_pilot(load_pilot()), depth=args.pilot_depth or 3))
    elif args.pairs_only:
        from mushroom_api import create_app as create_selected_app
        app = create_selected_app()
    else:
        app = create_app()
    reviews = []
    legge_by_id = {}
    if args.with_legge:
        for book_file in sorted(Path("content/books/analects").glob("book-*.json")):
            for item in json.loads(book_file.read_bytes())["passages"]:
                en = next((t["text"] for t in item.get("translations", []) if t.get("language") == "en"), "")
                if en:
                    legge_by_id[item["id"]] = en

    def timed_review(question, original, draft):
        start = perf_counter()
        ref = legge_by_id.get(draft.passageId, "") if (args.with_legge and question.locale == "en") else ""
        result = inference.review(
            question,
            original,
            draft,
            extra_checks=COVERAGE_CHECK if args.coverage_check else "",
            reference_translation=ref,
            reasoning=args.review_reasoning,
            model_name=args.review_model,
            num_predict=1024 if args.review_reasoning else 256,
        )
        reviews.append((result, perf_counter() - start))
        return result

    speaker_times = []

    def timed_speaker(explanation, person):
        start = perf_counter()
        result = inference.only_describes(explanation, person, model_name=args.review_model,
                                         reasoning=args.review_reasoning)
        elapsed = perf_counter() - start
        speaker_times.append(elapsed)
        # The benchmark issues one request at a time, immediately after its primary review.
        verdict, duration = reviews[-1]
        reviews[-1] = (verdict, duration + elapsed)
        return result

    app.state.review = timed_review
    app.state.only_describes = timed_speaker
    pairs_path = MATCHED_PATH if args.matched else SPEAKERS_PATH if args.speakers else PAIRS_PATH
    if args.exchanges:
        pairs_path = Path("evaluations/exchanges.json")
    if args.details:
        pairs_path = Path("evaluations/invented-details.json")
    pairs = json.loads(pairs_path.read_bytes())

    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        client.get("/readyz").raise_for_status()
        summary = {"annotationPilot": args.annotation_pilot,
                   "reviewer": "coverage" if args.coverage_check else "default",
                   "reviewModel": args.review_model,
                   "reviewReasoning": args.review_reasoning,
                   "withLegge": args.with_legge,
                   "fixture": pairs_path.stem}

        if args.annotation_pilot:
            summary["pilotDepth"] = args.pilot_depth or 3

        if not args.pairs_only:
            cases = {row["id"]: row for row in json.loads(Path("evaluations/open-inference.json").read_bytes())}

            def run(case, pid=None, draft=None):
                data = {"question": case["question"], "locale": case["language"]}
                if pid:
                    data["activePassageId"] = pid
                candidates = []

                def capture_candidates(question, texts):
                    candidates.extend(texts)
                    return inference.generate(question, texts) if draft is None else draft

                app.state.generate = capture_candidates
                before = len(reviews)
                response = client.post("/v1/answers", json=data)
                response.raise_for_status()
                answer = response.json()
                citation = next(iter(answer["citations"]), {})
                passed = answer_matches(case, {"status": answer["status"], **citation})
                print(json.dumps({"case": case["id"], "selected": pid, "passed": passed, "candidates": candidates,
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
            summary.update({"automatic": automatic, "selected": controls, "negativesRejected": rejected})

        pair_results = score_grounding_pairs(client, pairs, reviews)
        if args.evidence_check:
            from benchmark_evidence import evidence_matches, load_pilot, originals

            pilot = load_pilot()
            source = originals()
            questions = {pair["id"]: pair["question"] for pair in pairs}
            checked = []
            for row in pair_results["details"]:
                question = questions[row["case"].rsplit(":", 1)[0]]
                blocked = row["actual"] == "answered" and not evidence_matches(
                    question, source[row["passageId"]], pilot)
                row["evidenceBlocked"] = blocked
                actual = "insufficient_evidence" if blocked else row["actual"]
                checked.append(row | {"actual": actual, "passed": actual == row["expected"]})
            summary["evidenceCheck"] = pair_counts(checked)
        for entry in pair_results["details"]:
            print(json.dumps(entry, ensure_ascii=False), flush=True)
        summary.update({
            "pairsDirectAccepted": pair_results["directAccepted"],
            "pairsFalseRejections": pair_results["falseRejections"],
            "pairsRelatedRejected": pair_results["relatedRejected"],
            "pairsFalseAcceptances": pair_results["falseAcceptances"],
            "pairsTotal": pair_results["totalPairs"],
            "pairsByLanguage": pair_results["byLanguage"],
            "pairsInvalidReviews": pair_results["invalidReviews"],
            "medianReviewSeconds": median(t for _, t in reviews) if reviews else None,
            "speakerCalls": len(speaker_times),
            "speakerSeconds": sum(speaker_times),
        })
        print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
