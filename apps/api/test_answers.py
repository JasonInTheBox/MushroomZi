import json
from pathlib import Path

import anyio
import httpx
from ollama import ResponseError
import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from mushroom_api import AnswerStreamEvent, answer_stream_schema, approved_content_sha256, create_app, inference


TOKEN = "a" * 48
QUESTION = {"question": "What does the teacher advise?", "locale": "en", "activePassageId": "analects.01.16"}
VALID = {"status": "answered", "passageId": "analects.01.16", "quote": "患不知人也",
         "explanation": "Focus on understanding others."}
SUPPORTED = {"sourceSpeaker": "子", "answerSpeaker": "", "requiredTopic": "advice",
             "passageTopic": "knowing others", "relevant": True, "claimsSupported": True,
             "attributionCorrect": True}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("MUSHROOM_ZI_API_TOKEN", TOKEN)
    app = create_app()
    app.state.generate = lambda *args: VALID
    app.state.review = lambda *args: SUPPORTED
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as session:
        yield session


def test_auth_and_health(client):
    client.headers.clear()
    assert client.get("/healthz").status_code == 200
    assert client.post("/v1/answers", json=QUESTION).status_code == 401
    assert client.get("/readyz").status_code == 401


def test_no_default_token(monkeypatch):
    monkeypatch.delenv("MUSHROOM_ZI_API_TOKEN", raising=False)
    with pytest.raises(RuntimeError):
        create_app()


def test_verified_citation_and_language(client):
    def generate(question, texts, translations):
        assert question.locale == "zh" and VALID["quote"] in texts[VALID["passageId"]]
        return VALID | {"explanation": "先反省自己是否了解別人。"}

    client.app.state.generate = generate
    result = client.post("/v1/answers", json=QUESTION | {"locale": "zh"}).json()
    assert result["status"] == "answered" and result["sections"][0]["generated"]
    citation, = result["citations"]
    assert citation["passagePath"] == "/zh/passage/analects.01.16"
    assert citation["quote"] == VALID["quote"] and citation["sourceUrl"].startswith("https://")
    assert result["sections"][0]["citationIds"] == [citation["documentId"]]
    assert len(result["corpusRevision"]) == 64


def test_automatic_answer_is_bound_to_one_supplied_original(monkeypatch):
    monkeypatch.setenv("MUSHROOM_ZI_API_TOKEN", TOKEN)
    ids = ["analects.01.01", "analects.01.16", "analects.06.30", "analects.04.24"]
    app = create_app(lambda query: ids)
    app.state.review = lambda *args: SUPPORTED
    question = {"locale": "en", "question": "How should I respond to being misunderstood?"}
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as session:
        def generate(request, texts, translations):
            assert list(texts) == ids[:3]
            assert VALID["quote"] in texts["analects.01.16"]
            return VALID

        app.state.generate = generate
        result = session.post("/v1/answers", json=question).json()
        assert result["citations"][0]["passageId"] == "analects.01.16"
        for pid in ("analects.01.01", "analects.04.24"):
            app.state.generate = lambda *_: VALID | {"passageId": pid}
            assert session.post("/v1/answers", json=question).json()["citations"] == []
        ids.clear()
        assert session.post("/v1/answers", json=question).json()["status"] == "insufficient_evidence"


def test_retrieval_failure_is_private_and_selected_passage_still_works(monkeypatch):
    monkeypatch.setenv("MUSHROOM_ZI_API_TOKEN", TOKEN)

    def unavailable(query):
        raise ValueError("private index details")

    app = create_app(unavailable)
    app.state.review = lambda *args: SUPPORTED
    app.state.generate = lambda *_: VALID
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as session:
        response = session.post("/v1/answers", json=QUESTION | {"activePassageId": None})
        assert response.status_code == 503 and "private index" not in response.text
        assert session.post("/v1/answers", json=QUESTION).status_code == 200


@pytest.mark.parametrize("change", [{"question": "  "}, {"question": "x"*501}, {"locale": "fr"},
                                    {"activePassageId": "../secret"}, {"model": "other"}])
def test_rejects_invalid_input(client, change):
    response = client.post("/v1/answers", json=QUESTION | change)
    assert response.status_code == 422 and QUESTION["question"] not in response.text


@pytest.mark.parametrize("change", [{"passageId": "analects.04.24"}, {"quote": "invented"},
                                    {"quote": "。"}, {"status": "insufficient_evidence"}, {"extra": "unknown"}])
def test_fails_closed(client, change):
    client.app.state.generate = lambda *args: VALID | change
    response = client.post("/v1/answers", json=QUESTION)
    assert response.json()["status"] == "insufficient_evidence"
    assert response.json()["citations"] == [] and VALID["explanation"] not in response.text


def test_missing_passage_and_offline_model(client):
    def offline(*args):
        raise httpx.ConnectError("private details")

    client.app.state.generate = offline
    assert client.post("/v1/answers", json=QUESTION | {"activePassageId": "analects.99.99"}).status_code == 404
    response = client.post("/v1/answers", json=QUESTION)
    assert response.status_code == 503 and "private details" not in response.text


def test_model_readiness_is_separate_from_liveness(client, monkeypatch):
    from mushroom_api import inference

    monkeypatch.setattr(inference, "ready", lambda: False)
    assert client.get("/readyz").status_code == 503
    assert client.get("/healthz").status_code == 200


def test_model_slot_rejects_overlap_and_is_released(client):
    def overlapping(*args):
        assert client.post("/v1/answers", json=QUESTION).status_code == 429
        return VALID

    client.app.state.generate = overlapping
    assert client.post("/v1/answers", json=QUESTION).json()["status"] == "answered"
    client.app.state.generate = lambda *args: VALID | {"quote": "人"}
    assert client.post("/v1/answers", json=QUESTION).json()["status"] == "insufficient_evidence"


@pytest.mark.parametrize("change", [{"relevant": False}, {"claimsSupported": False},
                                    {"answerSpeaker": "人"}, {"sourceSpeaker": "子貢", "answerSpeaker": "子貢"},
                                    {"attributionCorrect": False}, {"claimsSupported": "yes"}, {"extra": True}])
def test_grounding_requires_three_explicit_checks(client, change):
    def review(question, original, draft, translation):
        assert original.startswith("子曰") and draft.quote in original
        assert client.post("/v1/answers", json=QUESTION).status_code == 429
        return SUPPORTED | change

    client.app.state.review = review
    result = client.post("/v1/answers", json=QUESTION)
    assert result.json()["status"] == "insufficient_evidence"
    assert not result.json()["citations"] and VALID["explanation"] not in result.text


def test_invalid_quote_skips_review_and_offline_review_withholds_draft(client):
    def unavailable(*args):
        raise httpx.ConnectError("private details")

    client.app.state.review = unavailable
    client.app.state.generate = lambda *_: VALID | {"quote": "君子"}
    assert client.post("/v1/answers", json=QUESTION).json()["status"] == "insufficient_evidence"
    client.app.state.generate = lambda *_: VALID
    response = client.post("/v1/answers", json=QUESTION)
    assert response.status_code == 503 and VALID["explanation"] not in response.text


@pytest.mark.parametrize("speaker, status", [("孔子", "answered"), ("曾子", "insufficient_evidence")])
def test_full_quote_includes_its_own_speaker(client, speaker, status):
    pid = "analects.04.17"
    client.app.state.generate = lambda *_: VALID | {
        "passageId": pid, "quote": "子曰。見賢思齊焉。 見不賢而內自省也。"}
    client.app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": speaker, "answerSpeaker": speaker}
    assert client.post("/v1/answers", json=QUESTION | {"activePassageId": pid}).json()["status"] == status


@pytest.mark.parametrize("speaker, status", [("孔子", "answered"), ("樊遲", "insufficient_evidence")])
def test_repeated_replies_have_one_explicit_speaker(client, speaker, status):
    pid = "analects.12.22"
    client.app.state.generate = lambda *_: VALID | {
        "passageId": pid, "quote": "樊遲問仁。子曰。愛人。問知。子曰。知人"}
    client.app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": speaker, "answerSpeaker": speaker}
    assert client.post("/v1/answers", json=QUESTION | {"activePassageId": pid}).json()["status"] == status


def test_speaker_alias_does_not_match_inside_another_name(client):
    client.app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": "子曰", "answerSpeaker": "孔子"}
    assert client.post("/v1/answers", json=QUESTION).json()["status"] == "answered"
    pid = "analects.01.04"
    client.app.state.generate = lambda *_: VALID | {"passageId": pid, "quote": "吾日三省吾身"}
    result = client.post("/v1/answers", json=QUESTION | {"activePassageId": pid})
    assert result.json()["status"] == "insufficient_evidence"


@pytest.mark.parametrize("speaker, status", [("Zigong", "answered"), ("Tsze-kung", "answered"),
                                            ("The exemplary person", "insufficient_evidence")])
def test_named_speaker_is_distinct_from_the_subject(client, speaker, status):
    pid = "analects.19.21"
    client.app.state.generate = lambda *_: VALID | {
        "passageId": pid, "quote": "更也、人皆仰之", "explanation": f"{speaker} uses the eclipse analogy."}
    client.app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": "子貢", "answerSpeaker": speaker}
    response = client.post("/v1/answers", json=QUESTION | {"activePassageId": pid})
    assert response.json()["status"] == status


ONLY_DESCRIBES = inference.only_describes
INVENTS_DETAIL = inference.invents_detail


@pytest.mark.parametrize("replies, status", [
    ([{"verdict": "faithful"}], "answered"),
    ([{"verdict": "invented"}, {"added": []}], "answered"),
    ([{"verdict": "invented"}, {"added": ["Ji River"]}], "insufficient_evidence"),
    ([{"verdict": "invented"}, {}], "insufficient_evidence"),
    ([{"verdict": "invented"}, ResponseError("stopped")], "insufficient_evidence"),
    ([{}, {"added": []}], "answered")])
def test_invented_details_are_withheld(client, monkeypatch, replies, status):
    pid, calls = "analects.09.17", []

    def invoke(system, data, schema, *, reasoning=False, **_):
        calls.append((data, reasoning))
        reply = replies[len(calls) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(inference, "invents_detail", INVENTS_DETAIL)
    monkeypatch.setattr(inference, "invoke", invoke)
    client.app.state.generate = lambda *_: VALID | {
        "passageId": pid, "quote": "逝者如斯夫", "explanation": "He stood by the Ji River."}
    response = client.post("/v1/answers", json=QUESTION | {"activePassageId": pid})
    assert response.json()["status"] == status and len(calls) == len(replies)
    assert [reasoning for _, reasoning in calls] == [False, True][:len(calls)]
    assert "stream" in calls[0][0]["translation"] and calls[0][0]["answer"] == "He stood by the Ji River."
    # An answer that already failed another check is not sent again.
    client.app.state.review = lambda *_: SUPPORTED | {"relevant": False}
    client.post("/v1/answers", json=QUESTION | {"activePassageId": pid})
    assert len(calls) == len(replies)


def test_annotations_setting(monkeypatch, tmp_path):
    from mushroom_api import resolve_annotations

    chosen, default = tmp_path / "chosen.json", tmp_path / "default.json"
    chosen.touch()
    default.touch()
    monkeypatch.delenv("MUSHROOM_ZI_ANNOTATIONS_PATH", raising=False)
    assert resolve_annotations() is None and resolve_annotations(default=default) == default
    monkeypatch.setenv("MUSHROOM_ZI_ANNOTATIONS_PATH", str(chosen))
    assert resolve_annotations(default=default) == chosen
    assert resolve_annotations("off", default) is None
    monkeypatch.setenv("MUSHROOM_ZI_ANNOTATIONS_PATH", "off")
    assert resolve_annotations(default=default) is None
    monkeypatch.setenv("MUSHROOM_ZI_ANNOTATIONS_PATH", str(tmp_path / "typo.json"))
    with pytest.raises(RuntimeError):
        resolve_annotations(default=default)


@pytest.mark.parametrize("notes", [None, "content/annotations/analects-pilot.json"])
def test_drafting_reads_legge_only_with_the_notes_and_cannot_quote_it(monkeypatch, notes):
    monkeypatch.setenv("MUSHROOM_ZI_API_TOKEN", TOKEN)
    monkeypatch.delenv("MUSHROOM_ZI_ANNOTATIONS_PATH", raising=False)
    drafts = []

    def invoke(system, data, schema, **_):
        drafts.append(data["passages"])
        return VALID | {"quote": "I will be afflicted that I do not know men"}

    monkeypatch.setattr(inference, "invoke", invoke)
    with TestClient(create_app(annotations_path=notes), headers={"Authorization": f"Bearer {TOKEN}"}) as session:
        response = session.post("/v1/answers", json=QUESTION).json()
    passage, = drafts[0]
    assert VALID["quote"] in passage["text"]
    assert ("I do not know men" in passage.get("translation", "")) == bool(notes)
    assert response["status"] == "insufficient_evidence" and response["citations"] == []


def test_reviewer_reads_legge_for_the_cited_passage(client):
    seen = []
    client.app.state.review = lambda *args: seen.append(args) or SUPPORTED
    assert client.post("/v1/answers", json=QUESTION).json()["status"] == "answered"
    assert VALID["quote"] in seen[0][1] and "I do not know men" in seen[0][3]


@pytest.mark.parametrize("pid, copied, cited", [
    # Another form of the same character, a misread character, and missing spaces.
    ("analects.08.02", "慎而無禮則葸。", "愼而無禮則葸"),
    ("analects.19.11", "大德不踰閩。", "大德不踰閑"),
    ("analects.02.04", "五十而知天命。", "五十而知天命"),
    # Too different, too short to be sure, or not from this passage.
    ("analects.08.02", "慎而有禮則安", None),
    ("analects.01.16", "患不知仁", None),
    ("analects.01.16", "己所不欲、勿施於人", None),
])
def test_slightly_miscopied_quotes_cite_the_source_text(client, pid, copied, cited):
    client.app.state.generate = lambda *_: VALID | {"passageId": pid, "quote": copied}
    citations = client.post("/v1/answers", json=QUESTION | {"activePassageId": pid}).json()["citations"]
    assert [c["quote"] for c in citations] == ([cited] if cited else [])


@pytest.mark.parametrize("name, status", [
    ("老師", "answered"), ("You", "answered"), ("說話者", "answered"), ("the speaker", "answered"),
    ("子貢", "insufficient_evidence")])
def test_everyday_words_for_the_speaker(client, name, status):
    client.app.state.review = lambda *_: SUPPORTED | {"answerSpeaker": name}
    assert client.post("/v1/answers", json=QUESTION).json()["status"] == status


@pytest.mark.parametrize("reply, status", [
    ({"role": "described"}, "answered"), ({"role": "speaker"}, "insufficient_evidence"),
    ({"role": "reported"}, "insufficient_evidence"), ({}, "insufficient_evidence")])
def test_subject_named_as_speaker_needs_a_clear_second_check(client, monkeypatch, reply, status):
    pid, answer = "analects.15.23", "The exemplary person does not dismiss words because of who says them."
    seen = []
    monkeypatch.setattr(inference, "only_describes", ONLY_DESCRIBES)
    monkeypatch.setattr(inference, "invoke", lambda system, data, schema, **_: seen.append(data) or reply)
    client.app.state.generate = lambda *_: VALID | {"passageId": pid, "quote": "不以人廢言", "explanation": answer}

    def ask():
        return client.post("/v1/answers", json=QUESTION | {"activePassageId": pid}).json()["status"]

    client.app.state.review = lambda *_: SUPPORTED | {"answerSpeaker": "君子"}
    assert ask() == status
    assert seen == [{"text": answer, "person": "君子"}]
    # Any other failed check is final, and a correct speaker needs no second call.
    client.app.state.review = lambda *_: SUPPORTED | {"answerSpeaker": "君子", "claimsSupported": False}
    assert ask() == "insufficient_evidence"
    client.app.state.review = lambda *_: SUPPORTED | {"answerSpeaker": "孔子", "sourceSpeaker": "子"}
    assert ask() == "answered"
    assert len(seen) == 1


def test_timeout_releases_model_slot(client):
    def slow_fail(*args):
        raise httpx.ReadTimeout("timed out")

    client.app.state.generate = slow_fail
    assert client.post("/v1/answers", json=QUESTION).status_code == 503
    client.app.state.generate = lambda *args: VALID
    assert client.post("/v1/answers", json=QUESTION).json()["status"] == "answered"


@pytest.mark.parametrize("pid, quote, source_speaker, alias", [
    ("analects.12.24", "君子以文會友", "曾子", "Zengzi"),
    ("analects.01.13", "信近於義、言可復也", "有子", "Youzi"),
    ("analects.12.17", "政者、正也", "孔子對曰", "Confucius"),
])
def test_additional_disciple_aliases_match_original(client, pid, quote, source_speaker, alias):
    client.app.state.generate = lambda *_: VALID | {"passageId": pid, "quote": quote}
    client.app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": source_speaker, "answerSpeaker": alias}
    assert client.post("/v1/answers", json=QUESTION | {"activePassageId": pid}).json()["status"] == "answered"


@pytest.mark.parametrize("source_speaker, answer_speaker, status", [
    ("子", "Confucius", "answered"),
    ("子貢", "Confucius", "answered"),
    ("子貢", "Zigong", "insufficient_evidence"),
])
def test_dialogue_questioner_is_not_treated_as_reply_speaker(client, source_speaker, answer_speaker, status):
    pid = "analects.15.24"
    client.app.state.generate = lambda *_: VALID | {"passageId": pid, "quote": "其恕乎。己所不欲、勿施於人"}
    client.app.state.review = lambda *_: SUPPORTED | {
        "sourceSpeaker": source_speaker, "answerSpeaker": answer_speaker,
    }
    response = client.post("/v1/answers", json=QUESTION | {"activePassageId": pid})
    assert response.json()["status"] == status


@pytest.mark.parametrize("quote", [
    "夫子之道、忠恕而已矣",
    "子曰、參乎、吾道一以貫之。曾子曰、唯。子出。門人問曰、何謂也。曾子曰、夫子之道、忠恕而已矣。",
])
def test_earlier_speaker_in_dialogue_cannot_claim_later_quote(client, quote):
    pid = "analects.04.15"
    client.app.state.generate = lambda *_: VALID | {"passageId": pid, "quote": quote}
    client.app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": "子", "answerSpeaker": "Confucius"}
    assert client.post("/v1/answers", json=QUESTION | {"activePassageId": pid}).json()["status"] == "insufficient_evidence"


def parse_sse(text):
    adapter = TypeAdapter(AnswerStreamEvent)
    events = []
    for frame in text.strip().split("\n\n"):
        if not frame.strip():
            continue
        lines = dict(line.split(": ", 1) for line in frame.splitlines() if ": " in line)
        payload = json.loads(lines["data"])
        events.append(adapter.validate_python({"event": lines["event"], **payload}))
    return events


def test_sse_stream_selected_passage_emits_typed_progress_and_final(client):
    response = client.post("/v1/answers", json=QUESTION, headers={"Accept": "text/event-stream"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    assert [(e.event, getattr(e, "stage", None)) for e in events] == [
        ("progress", "generating"),
        ("progress", "reviewing"),
        ("final", None),
    ]
    assert events[-1].response.status == "answered"
    assert events[-1].response.citations[0].passageId == "analects.01.16"


def test_sse_stream_with_retrieval_emits_retrieving_stage(monkeypatch):
    monkeypatch.setenv("MUSHROOM_ZI_API_TOKEN", TOKEN)
    app = create_app(lambda query: ["analects.01.16"])
    app.state.generate = lambda *_: VALID
    app.state.review = lambda *_: SUPPORTED
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as session:
        response = session.post(
            "/v1/answers",
            json={"question": "How should I respond when misunderstood?", "locale": "en"},
            headers={"Accept": "text/event-stream"},
        )
    events = parse_sse(response.text)
    assert [e.stage for e in events if e.event == "progress"] == ["retrieving", "generating", "reviewing"]
    assert events[-1].event == "final" and events[-1].response.status == "answered"


def test_sse_stream_model_error_emits_error_event_and_releases_slot(client):
    def offline(*args):
        raise httpx.ConnectError("private host unreachable")

    client.app.state.generate = offline
    response = client.post("/v1/answers", json=QUESTION, headers={"Accept": "text/event-stream"})
    assert response.status_code == 200
    events = parse_sse(response.text)
    assert events[-1].event == "error"
    assert events[-1].code == "model_unavailable" and events[-1].retryable is True
    assert "private host" not in response.text

    client.app.state.generate = lambda *_: VALID
    assert client.post("/v1/answers", json=QUESTION).json()["status"] == "answered"


def test_sse_stream_early_disconnect_releases_model_slot(client):
    body = json.dumps(QUESTION).encode()
    chunks = []

    async def disconnect_after_first_chunk():
        sent_req = False
        disconnected = anyio.Event()

        async def receive():
            nonlocal sent_req
            if not sent_req:
                sent_req = True
                return {"type": "http.request", "body": body, "more_body": False}
            await disconnected.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.body" and message.get("body"):
                chunks.append(message["body"].decode())
                disconnected.set()

        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": "POST", "scheme": "http", "path": "/v1/answers", "raw_path": b"/v1/answers",
            "query_string": b"", "headers": [
                (b"authorization", f"Bearer {TOKEN}".encode()),
                (b"accept", b"text/event-stream"),
                (b"content-type", b"application/json"),
            ],
        }
        await client.app(scope, receive, send)

    anyio.run(disconnect_after_first_chunk)
    assert chunks and chunks[0].startswith("event: progress\n")
    assert client.post("/v1/answers", json=QUESTION).json()["status"] == "answered"


def test_checked_in_answer_stream_schema_matches_models():
    schema_file = Path("apps/api/schemas/v1-answer-stream.schema.json")
    assert schema_file.exists()
    assert json.loads(schema_file.read_bytes()) == answer_stream_schema()


@pytest.mark.parametrize("source_speaker, answer_speaker, status", [
    ("孔子", "Confucius", "answered"),
    ("孔子", "Zigong", "insufficient_evidence"),
])
def test_bare_reply_in_dialogue_is_not_misattributed_to_questioner(client, source_speaker, answer_speaker, status):
    pid = "analects.12.07"
    client.app.state.generate = lambda *_: VALID | {
        "passageId": pid, "quote": "去食。自古皆有死。民無信不立",
    }
    client.app.state.review = lambda *_: SUPPORTED | {
        "sourceSpeaker": source_speaker, "answerSpeaker": answer_speaker,
    }
    assert client.post("/v1/answers", json=QUESTION | {"activePassageId": pid}).json()["status"] == status


@pytest.mark.parametrize("answer_speaker, status", [
    ("Confucius", "answered"),
    ("宰予", "insufficient_evidence"),
])
def test_post_narration_quote_with_explicit_speaker_matches(client, answer_speaker, status):
    pid = "analects.05.10"
    client.app.state.generate = lambda *_: VALID | {"passageId": pid, "quote": "子曰。朽木不可雕也"}
    client.app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": "子", "answerSpeaker": answer_speaker}
    assert client.post("/v1/answers", json=QUESTION | {"activePassageId": pid}).json()["status"] == status


def test_non_speaker_yue_inside_opening_quote_does_not_reject_speaker(client):
    pid = "analects.15.16"
    client.app.state.generate = lambda *_: VALID | {"passageId": pid, "quote": "子曰。不曰。如之何"}
    client.app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": "子", "answerSpeaker": "Confucius"}
    assert client.post("/v1/answers", json=QUESTION | {"activePassageId": pid}).json()["status"] == "answered"


@pytest.mark.parametrize("placeholder", ["", "無", "answer", "None", "N/A"])
def test_empty_speaker_placeholders_do_not_cause_false_rejection(client, placeholder):
    pid = "analects.02.03"
    client.app.state.generate = lambda *_: VALID | {"passageId": pid, "quote": "道之以德、齊之以禮、有恥且格"}
    client.app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": "子", "answerSpeaker": placeholder}
    assert client.post("/v1/answers", json=QUESTION | {"activePassageId": pid}).json()["status"] == "answered"


def test_narration_and_embedded_quotes_cannot_establish_a_speaker():
    from mushroom_api import approved_turn_speaker

    pilot = json.loads(Path("content/annotations/analects-pilot.json").read_bytes())
    rows = {r["passageId"]: r for r in pilot["passages"]}
    for pid, quote in [("analects.05.14", "子路有聞"), ("analects.16.13", "學詩乎")]:
        turns = rows[pid]["turns"]
        text = "".join(t["text"] for t in turns)
        assert approved_turn_speaker(turns, {}, text, quote) == "__ambiguous__"


def test_editing_an_approved_annotation_cancels_its_approval(tmp_path):
    from mushroom_api import load_approved_turns, load_originals

    data = json.loads(Path("content/annotations/analects-pilot.json").read_bytes())
    originals, _ = load_originals()
    path = tmp_path / "edited.json"
    # Every committed approval must be readable here, which also keeps both digests identical.
    approved = {row["passageId"] for row in data["passages"] if row["reviewStatus"] == "approved"}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_approved_turns(path, originals).keys() == approved
    row = next(row for row in data["passages"] if row["passageId"] == "analects.12.07")
    row["turns"][3]["speaker"] = "zigong"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_approved_turns(path, originals).keys() == approved - {"analects.12.07"}


def test_approved_turns_resolve_contextual_and_block_reported_speech(monkeypatch, tmp_path):
    pilot = json.loads(Path("content/annotations/analects-pilot.json").read_bytes())
    for row in pilot["passages"]:
        if row["passageId"] in {"analects.12.07", "analects.12.22"}:
            row.update(reviewStatus="approved", reviewedBy="Jason", reviewedAt="2026-12-20T22:00:00Z",
                       approvedSha256=approved_content_sha256(row))
    ann_file = tmp_path / "approved.json"
    ann_file.write_text(json.dumps(pilot, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setenv("MUSHROOM_ZI_API_TOKEN", TOKEN)
    app = create_app(annotations_path=ann_file)
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as session:
        # Even if the 8B reviewer wrongly writes sourceSpeaker=子貢, approved turns resolve 12.07 reply to Confucius.
        pid = "analects.12.07"
        app.state.generate = lambda *_: VALID | {"passageId": pid, "quote": "去食。自古皆有死。民無信不立"}
        app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": "子貢", "answerSpeaker": "Confucius"}
        assert session.post("/v1/answers", json=QUESTION | {"activePassageId": pid}).json()["status"] == "answered"

        # And claiming Zigong spoke that reply is deterministically rejected even if reviewer agrees.
        app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": "子貢", "answerSpeaker": "Zigong"}
        assert session.post(
            "/v1/answers", json=QUESTION | {"activePassageId": pid}
        ).json()["status"] == "insufficient_evidence"

        # Approved reported speech in 12.22 fails closed for single-speaker attribution.
        pid_rep = "analects.12.22"
        # The same saying occurs directly and inside Fan Chi's report. A quote alone cannot locate it.
        app.state.generate = lambda *_: VALID | {"passageId": pid_rep, "quote": "擧直錯諸枉、能使枉者直"}
        app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": "子", "answerSpeaker": "Confucius"}
        assert session.post(
            "/v1/answers", json=QUESTION | {"activePassageId": pid_rep}
        ).json()["status"] == "insufficient_evidence"
        app.state.generate = lambda *_: VALID | {"passageId": pid_rep, "quote": "吾見於夫子而問知"}
        app.state.review = lambda *_: SUPPORTED | {"sourceSpeaker": "樊遲", "answerSpeaker": "Fan Chi"}
        assert session.post(
            "/v1/answers", json=QUESTION | {"activePassageId": pid_rep}
        ).json()["status"] == "insufficient_evidence"
