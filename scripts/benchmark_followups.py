"""Ask the second question of a two-turn chat live. The first turn is supplied, so only the follow-up is tested."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import secrets
from time import perf_counter
from uuid import uuid4

from benchmark_approved_answers import outcome


def main():
    from fastapi.testclient import TestClient
    from mushroom_api import conversations, load_originals
    import retrieval_api

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", choices=("dev", "new"), default="dev")
    args = parser.parse_args()
    originals, _ = load_originals()
    token = secrets.token_hex()
    os.environ["MUSHROOM_ZI_API_TOKEN"] = token
    app = retrieval_api.create_app()
    store, graph, rows = conversations.InMemoryConversationStore(), app.state.conv_graph, []
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        client.get("/readyz").raise_for_status()
        for case in json.loads(Path("evaluations/follow-ups.json").read_bytes()):
            if not case["id"].startswith(args.set):
                continue
            pid = case["firstPassageId"]
            source = originals[pid]["source"]
            answer = {"status": "answered", "sections": [{"text": case["firstAnswer"]}], "citations": [{
                "documentId": f"{pid}.original#whole", "passageId": pid,
                "passagePath": f"/{case['language']}/passage/{pid}", "sourceTitle": source["title"],
                "sourceUrl": source["url"], "locator": source["citation"], "quote": originals[pid]["text"][:20],
                "contentHash": hashlib.sha256(originals[pid]["text"].encode()).hexdigest()}]}
            cid, turn = store.create("reader").id, str(uuid4())
            claim = store.claim_turn(cid, "reader", turn, "seed")
            store.commit_turn(cid, "reader", turn, claim.lease_version, "seed", case["firstQuestion"], answer)
            start = perf_counter()
            state = graph.run_turn(cid, str(uuid4()), case["question"], case["language"], None,
                                   store.get(cid, "reader").messages)
            answer = state["answer"]
            row = {"case": case["id"], "kind": case["kind"], "question": case["question"],
                   "outcome": outcome(answer, case["targets"], None), "seconds": round(perf_counter() - start, 2),
                   "query": state["rewritten_query"], "found": state["evidence_ids"],
                   "inTopThree": not case["targets"] or bool(set(case["targets"]) & set(state["evidence_ids"])),
                   "citation": next((c["passageId"] for c in answer["citations"]), None),
                   "text": answer["sections"][0]["text"]}
            print(json.dumps(row, ensure_ascii=False), flush=True)
            rows.append(row)
    for kind in dict.fromkeys(row["kind"] for row in rows):
        group = [row for row in rows if row["kind"] == kind]
        print(json.dumps({"kind": kind, "questions": len(group), "inTopThree": sum(r["inTopThree"] for r in group),
                          **Counter(row["outcome"] for row in group)}))


if __name__ == "__main__":
    main()
