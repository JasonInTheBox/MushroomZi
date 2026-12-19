import httpx
import pytest
from fastapi.testclient import TestClient

from mushroom_api import create_app


TOKEN = "a" * 48
QUESTION = {"question": "What does the teacher advise?", "locale": "en", "activePassageId": "analects.01.16"}
VALID = {"status": "answered", "passageId": "analects.01.16", "quote": "患不知人也",
         "explanation": "Focus on understanding others."}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("MUSHROOM_ZI_API_TOKEN", TOKEN)
    app = create_app()
    app.state.generate = lambda *args: VALID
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
    def generate(question, texts):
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
    question = {"locale": "en", "question": "How should I respond to being misunderstood?"}
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as session:
        def generate(request, texts):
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
