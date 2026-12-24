"""Tests for Phase 9A.2 editorial annotation review workflow and loopback UI."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from passage_annotations import PILOT, load_pilot
from review_annotations import apply_decision, format_passage_view, make_review_server, review_summary


def copy_pilot(tmp_path):
    dest = tmp_path / "analects-pilot.json"
    dest.write_bytes(PILOT.read_bytes())
    return dest


def test_review_summary_and_passage_view():
    summary = review_summary(PILOT)
    assert summary["total"] == len(load_pilot().passages)
    assert sum(summary["counts"].values()) == summary["total"]
    assert any(item["passageId"] == "analects.12.07" for item in summary["flaggedTurns"])

    view = format_passage_view("analects.12.07", PILOT)
    assert "analects.12.07" in view
    assert "contextual" in view
    assert "子貢問政" in view
    assert "Reported speaker" in format_passage_view("analects.12.22", PILOT)
    assert "Subject: zai-yu" in format_passage_view("analects.05.10", PILOT)


def test_apply_decision_enforces_provenance_and_reset(tmp_path):
    path = copy_pilot(tmp_path)

    with pytest.raises(ValueError, match="reviewer"):
        apply_decision("analects.01.01", "approved", reviewer="", path=path)

    approved = apply_decision(
        "analects.01.01", "approved", reviewer="Jason", note="Verified against Legge I.I", path=path
    )
    assert approved["reviewStatus"] == "approved"
    assert approved["reviewedBy"] == "Jason"
    assert approved["reviewedAt"].endswith("Z")
    assert approved["reviewNote"] == "Verified against Legge I.I"
    assert load_pilot(path).passages[0].review_status == "approved"

    flagged = apply_decision(
        "analects.12.22", "needs_revision", reviewer="Jason", note="Mark nested speech as reported", path=path
    )
    assert flagged["reviewStatus"] == "needs_revision"
    assert load_pilot(path).passages[0].review_status == "approved"
    assert review_summary(path)["counts"]["needs_revision"] >= 1

    # An edit cancels the approval, leaves other rows reviewable, and a new approval restores it.
    data = json.loads(path.read_bytes())
    data["passages"][0]["teaching"]["en"] = "Edited after approval."
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_pilot(path).passages[0].review_status == "needs_revision"
    apply_decision("analects.01.01", "approved", reviewer="Jason", path=path)
    assert load_pilot(path).passages[0].review_status == "approved"

    reset = apply_decision("analects.01.01", "draft", path=path)
    assert reset["reviewStatus"] == "draft"
    assert "reviewedBy" not in reset and "reviewedAt" not in reset
    assert load_pilot(path).passages[0].review_status == "draft"


def test_unresolved_speakers_block_approval(tmp_path):
    path = copy_pilot(tmp_path)
    data = json.loads(path.read_bytes())
    row = next(p for p in data["passages"] if p["passageId"] == "analects.19.14")
    row["turns"][0].update(speaker="unresolved", attribution="contextual")
    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="unresolved speaker"):
        apply_decision("analects.19.14", "approved", reviewer="Editor", path=path)
    assert path.read_bytes() == before


def test_reported_attribution_is_accepted_by_schema(tmp_path):
    path = copy_pilot(tmp_path)
    data = json.loads(path.read_bytes())
    row = next(p for p in data["passages"] if p["passageId"] == "analects.12.22")
    row["turns"][-2]["attribution"] = "reported"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    loaded = load_pilot(path)
    target = next(p for p in loaded.passages if p.passage_id == "analects.12.22")
    assert target.turns[-2].attribution == "reported"


def test_loopback_review_server_get_and_post(tmp_path):
    path = copy_pilot(tmp_path)
    server = make_review_server(path, port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base}/") as resp:
            assert resp.status == 200
            assert "Annotation Review" in resp.read().decode("utf-8")

        with urllib.request.urlopen(f"{base}/api/passages") as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            assert payload["summary"]["total"] == len(payload["passages"])
            assert payload["passages"][0]["source"]["original"].startswith("子曰")
            assert len(payload["passages"]) == 502 and not payload["sourceOnly"]
            trust = next(r for r in payload["passages"] if r["passageId"] == "analects.12.07")
            assert "said the Master" in trust["parallel"][3]["english"]
            assert all(t["english"] in trust["source"]["translation"] for t in trust["parallel"])
            assert all(r["source"]["evidence"]["quote"] in r["source"]["original"] for r in payload["passages"])

        req = urllib.request.Request(
            f"{base}/api/decide",
            data=json.dumps({
                "passageId": "analects.01.01",
                "decision": "approved",
                "reviewer": "Jason",
                "note": "Checked",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            updated = json.loads(resp.read().decode("utf-8"))
            assert updated["reviewStatus"] == "approved" and updated["reviewedBy"] == "Jason"

        bad_req = urllib.request.Request(
            f"{base}/api/decide",
            data=json.dumps({"passageId": "analects.01.01", "decision": "approved", "reviewer": ""}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(bad_req)
        assert exc.value.code == 400

        # The page's own requests carry its origin; other sites and rebound host names are refused.
        def decide(headers):
            body = json.dumps({"passageId": "analects.12.07", "decision": "approved", "reviewer": "X"}).encode()
            return urllib.request.urlopen(urllib.request.Request(f"{base}/api/decide", data=body, headers=headers))

        before = path.read_bytes()
        for headers in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": "http://127.0.0.1:1"},
                        {"Host": f"evil.example:{port}", "Origin": f"http://evil.example:{port}"}):
            with pytest.raises(urllib.error.HTTPError) as exc:
                decide(headers)
            assert exc.value.code == 403
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(urllib.request.Request(f"{base}/api/passages", headers={"Host": "evil.example"}))
        assert exc.value.code == 403
        assert path.read_bytes() == before
        with decide({"Host": f"localhost:{port}", "Origin": f"http://localhost:{port}"}) as resp:
            assert resp.status == 200
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
