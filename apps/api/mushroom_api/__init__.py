"""Private passage questions for a single local operator."""
import hashlib
import json
import os
import re
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal, Union
from uuid import UUID

import anyio
import httpx
from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from ollama import ResponseError
import psycopg
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from starlette.exceptions import HTTPException

from . import auth, conversations, graph, inference, observability
from .conversations import Citation


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=500)
    locale: Literal["en", "zh"]
    activePassageId: str | None = Field(default=None, pattern=r"^analects\.[0-9]{2}\.[0-9]{2}$")


class Section(BaseModel):
    kind: Literal["interpretation", "notice"]
    text: str
    generated: bool
    citationIds: list[str]


class Answer(BaseModel):
    status: Literal["answered", "insufficient_evidence"]
    corpusRevision: str
    sections: list[Section]
    citations: list[Citation]


class ChatRequest(Question):
    turnId: UUID


class TurnResponse(Answer):
    turnId: str


class ProgressEvent(BaseModel):
    event: Literal["progress"] = "progress"
    stage: Literal["retrieving", "generating", "reviewing"]


class FinalEvent(BaseModel):
    event: Literal["final"] = "final"
    response: Answer


class ErrorEvent(BaseModel):
    event: Literal["error"] = "error"
    code: Literal["model_unavailable", "request_failed"]
    requestId: str
    retryable: bool


AnswerStreamEvent = Annotated[
    Union[ProgressEvent, FinalEvent, ErrorEvent],
    Field(discriminator="event"),
]


def format_sse(event: ProgressEvent | FinalEvent | ErrorEvent) -> str:
    payload = event.model_dump(exclude={"event"})
    return f"event: {event.event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def answer_stream_schema() -> dict:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "MushroomZiAnswerStreamV1",
        "x-schema-version": "1.0.0",
        "question": Question.model_json_schema(),
        "answer": Answer.model_json_schema(),
        "streamEvent": TypeAdapter(AnswerStreamEvent).json_schema(),
        "conversation": TypeAdapter(Union[
            ChatRequest, TurnResponse, conversations.ConversationList, conversations.ConversationDetail,
        ]).json_schema(),
    }


def load_originals():
    originals = {}
    for path in sorted(Path("content/books/analects").glob("book-*.json")):
        for passage in json.loads(path.read_bytes())["passages"]:
            originals[passage["id"]] = passage["original"]
    if not originals:
        raise RuntimeError("Start the API from the repository root")
    revision = hashlib.sha256(json.dumps(originals, sort_keys=True).encode()).hexdigest()
    return originals, revision


def load_translations():
    """Legge's public-domain English by passage, used to draft, review and check answers, never as a citation."""
    return {passage["id"]: item["text"]
            for path in sorted(Path("content/books/analects").glob("book-*.json"))
            for passage in json.loads(path.read_bytes())["passages"]
            for item in passage["translations"] if item["translator"] == "James Legge"}


SPEAKER_ALIASES = {
    "子": "孔子", "confucius": "孔子", "the master": "孔子", "老師": "孔子",
    "zigong": "子貢", "zi gong": "子貢", "tsze-kung": "子貢",
    "zengzi": "曾子", "tsang": "曾子", "youzi": "有子",
}


def speech_markers(text):
    # Yield normalized speakers for explicit "X曰" / "X對曰" speech markers and None for bare
    # contextual replies ("曰" / "對曰"), ignoring questioners ("X問曰") and non-speaker clauses.
    matches = re.findall(r"(?:^|[。、，,\s])([一-鿿]{0,3}?)(?:對)?曰", text)
    for raw in matches:
        if not raw:
            yield None
            continue
        if raw.endswith("問") or raw in {"不", "雖", "或"} or "謂" in raw:
            continue
        yield SPEAKER_ALIASES.get(raw.casefold(), raw)


def approved_content_sha256(row: dict) -> str:
    """Match content_sha256 in scripts/passage_annotations.py, which the installed package cannot import."""
    review = {"reviewStatus", "reviewedBy", "reviewedAt", "reviewNote", "approvedSha256"}
    content = {key: value for key, value in row.items() if key not in review}
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def resolve_annotations(path=None, default=None) -> Path | None:
    """Pick the notes file: explicit path, then the environment, then default. "off" turns the notes off."""
    path = path or os.getenv("MUSHROOM_ZI_ANNOTATIONS_PATH") or default
    if not path or str(path) == "off":
        return None
    # A mistyped path would silently draft with Legge but search without the notes, which did worse.
    if not Path(path).is_file():
        raise RuntimeError(f"Annotations file not found: {path}")
    return Path(path)


def load_approved_turns(path: Path | None, originals: dict) -> dict[str, tuple[list[dict], dict[str, str]]]:
    """Load approved turn spans whose source and approved content are both unchanged."""
    if path is None or not path.exists():
        return {}
    data = json.loads(path.read_bytes())
    alias_to_canonical = {}
    for person_id, aliases in data.get("people", {}).items():
        if not aliases:
            continue
        canonical = SPEAKER_ALIASES.get(aliases[0].casefold(), aliases[0])
        alias_to_canonical[person_id] = canonical
        for alias in aliases:
            alias_to_canonical[alias.casefold()] = canonical
    approved = {}
    for row in data.get("passages", []):
        if row.get("reviewStatus") != "approved" or not (row.get("reviewedBy") and row.get("reviewedAt")):
            continue
        if row.get("approvedSha256") != approved_content_sha256(row):
            continue
        pid = row.get("passageId")
        original = originals.get(pid)
        if not original:
            continue
        if hashlib.sha256(original["text"].encode()).hexdigest() != row.get("originalSha256"):
            continue
        approved[pid] = (row.get("turns", []), alias_to_canonical)
    return approved


def approved_turn_speaker(turns: list[dict], alias_map: dict[str, str], text: str, quote: str) -> str | None:
    """Resolve the speaker of quote from approved turn spans. Returns '__ambiguous__' for reported/multi-speaker."""
    if not quote or quote not in text:
        return None
    # The draft has no offset. A later repetition may be reported speech (12.22).
    starts = [i for i in range(len(text)) if text.startswith(quote, i)]
    overlapping = [t for t in turns if any(t["start"] < i + len(quote) and t["end"] > i for i in starts)]
    if not overlapping:
        return None
    if any(t.get("attribution") in {"reported", "narration"} or t.get("embeddedQuote") for t in overlapping):
        return "__ambiguous__"
    speakers = {alias_map.get(t["speaker"], t["speaker"]) for t in overlapping}
    return next(iter(speakers)) if len(speakers) == 1 else "__ambiguous__"


EMPTY_SPEAKER_PLACEHOLDERS = {"", "无", "無", "none", "n/a", "unknown", "answer", "the passage",
                              "you", "the speaker", "說話者"}


def speaker_matches(verdict, text, quote="", approved_turns=None):
    if verdict.answerSpeaker.strip().casefold() in EMPTY_SPEAKER_PLACEHOLDERS:
        return True
    # 子 and 孔子 can both denote the Master. Never match 子 inside e.g. 曾子 or questioners in X問曰.
    def normalize(name):
        name = name.removesuffix("對曰").removesuffix("曰")
        return SPEAKER_ALIASES.get(name.casefold(), name)

    speaker = normalize(verdict.answerSpeaker)
    if not speaker:
        return False
    if approved_turns is not None:
        turns, alias_map = approved_turns
        expected = approved_turn_speaker(turns, alias_map, text, quote)
        if expected == "__ambiguous__":
            return False
        if expected:
            return speaker == expected or alias_map.get(verdict.answerSpeaker.casefold()) == expected
    prefix = text[:text.find(quote)] if quote and quote in text else text
    # If the quote itself contains speech markers (opening or post-narration), every marker must
    # explicitly identify the same speaker so multi-speaker dialogues are not attributed to one person.
    if quote and "曰" in quote:
        quote_markers = list(speech_markers(quote))
        if quote_markers:
            return None not in quote_markers and set(quote_markers) == {speaker}
    prefix_markers = list(speech_markers(prefix))
    if prefix_markers:
        if prefix_markers[-1] is not None:
            return speaker == prefix_markers[-1]
        # Contextual bare 曰 / 對曰 reply (e.g. 12.07): do not misattribute to an earlier speaker;
        # require reviewer agreement between sourceSpeaker and answerSpeaker.
        return speaker == normalize(verdict.sourceSpeaker)
    if speaker != normalize(verdict.sourceSpeaker):
        return False
    forms = ("子", "孔子") if speaker == "孔子" else (speaker,)
    return any(re.search(r"(?<![一-鿿])" + re.escape(name) + r"(?:對)?曰", prefix) for name in forms)


def source_quote(text, quote):
    """Find the source wording of a slightly miscopied quote, such as 慎 for 愼 or a changed space."""
    if quote in text:
        return quote
    source = [(i, char) for i, char in enumerate(text) if re.match(r"[一-鿿]", char)]
    copied = re.findall(r"[一-鿿]", quote)
    if len(copied) < 5:
        return quote
    # The best window of equal length. At most one character in five may differ.
    score, start = max(((sum(a == b for (_, a), b in zip(source[i:], copied)), -i)
                        for i in range(len(source) - len(copied) + 1)), default=(0, 0))
    if score * 5 < len(copied) * 4:
        return quote
    return text[source[-start][0]:source[-start + len(copied) - 1][0] + 1]


def draft_has_quote(evidence, draft):
    original = evidence.get(draft.passageId) if draft else None
    return bool(
        original and draft.status == "answered" and draft.explanation
        and len(re.findall(r"[一-鿿]", draft.quote)) >= 2 and draft.quote in original["text"]
    )


def checked_answer(question, evidence, draft, revision, review, approved_turns_by_id=None, *, only_describes=None,
                   translations=None):
    original = evidence.get(draft.passageId) if draft else None
    translation = (translations or {}).get(draft.passageId, "") if draft else ""
    reason = None
    if not evidence:
        reason = "no_candidates"
    elif draft is None:
        reason = "invalid_draft"
    elif draft.status != "answered":
        reason = "no_answer"
    elif not draft_has_quote(evidence, draft):
        reason = "invalid_quote"
    else:
        turns = approved_turns_by_id.get(draft.passageId) if approved_turns_by_id else None
        try:
            with observability.stage("reviewMs"):
                verdict = inference.Review.model_validate(review(
                    question, original["text"], draft, translation))
        except (ValidationError, json.JSONDecodeError):
            reason = "invalid_review"
        else:
            if not verdict.relevant:
                reason = "irrelevant"
            elif not verdict.claimsSupported:
                reason = "unsupported"
            elif not verdict.attributionCorrect:
                reason = "attribution"
            elif not speaker_matches(verdict, original["text"], draft.quote, approved_turns=turns):
                with observability.stage("speakerMs"):
                    classify = only_describes or inference.only_describes
                    if not classify(draft.explanation, verdict.answerSpeaker):
                        reason = "speaker"
            if not reason:
                with observability.stage("detailMs"):
                    if inference.invents_detail(original["text"], translation, draft.explanation):
                        reason = "invented_detail"
    if reason:
        observability.record(validationReason=reason)
        notice = ("I couldn't verify an answer from the available passages." if question.locale == "en"
                  else "無法根據現有章節核實答案。")
        return Answer(status="insufficient_evidence", corpusRevision=revision, citations=[],
                      sections=[Section(kind="notice", text=notice, generated=False, citationIds=[])])

    pid = draft.passageId
    source = original["source"]
    citation = Citation(documentId=f"{pid}.original#whole", passageId=pid,
                        passagePath=f"/{question.locale}/passage/{pid}", sourceTitle=source["title"],
                        sourceUrl=source["url"], locator=source["citation"],
                        contentHash=hashlib.sha256(original["text"].encode()).hexdigest(), quote=draft.quote)
    section = Section(kind="interpretation", text=draft.explanation, generated=True,
                      citationIds=[citation.documentId])
    return Answer(status="answered", corpusRevision=revision, sections=[section], citations=[citation])


def create_app(retrieve=None, fetch_jwks=None, store=None, annotations_path=None):
    authenticate = auth.build_authenticator(fetch_jwks=fetch_jwks)
    originals, revision = load_originals()
    translations = load_translations()
    ann_path = resolve_annotations(annotations_path)
    approved_turns = load_approved_turns(ann_path, originals)

    def generate(question, texts):
        observability.record(candidateCount=len(texts))
        if not texts:
            return None
        with observability.stage("generateMs"):
            try:
                # Without the approved notes, Legge's English led Qwen to cite more wrong passages.
                english = {pid: translations[pid] for pid in texts} if ann_path else None
                draft = inference.Draft.model_validate(app.state.generate(question, texts, english))
                if draft.passageId in texts:
                    draft.quote = source_quote(texts[draft.passageId], draft.quote)
                return draft
            except (ValidationError, json.JSONDecodeError):
                return None

    def verify_answer(question, evidence, draft, rev, review_fn):
        return checked_answer(question, evidence, draft, rev, review_fn, approved_turns_by_id=approved_turns,
                              only_describes=app.state.only_describes, translations=translations)

    database_url = os.getenv("MUSHROOM_ZI_DATABASE_URL", "").strip()
    if store is not None:
        conv_store = store
    elif database_url:
        conv_store = conversations.PostgresConversationStore(database_url, corpus_revision=revision)
    else:
        conv_store = conversations.InMemoryConversationStore()
    app = FastAPI(title="Mushroom Zi private inference", version="0.1.0", docs_url=None, redoc_url=None)
    cors_origins = [
        origin.strip()
        for origin in os.getenv("MUSHROOM_ZI_CORS_ORIGINS", "").split(",")
        if origin.strip()
    ]
    app.add_middleware(observability.TraceMiddleware, revision=revision, model=inference.MODEL)
    app.state.model_revision = None
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Accept", "X-Request-Id"],
            expose_headers=["X-Request-Id"],
        )
    app.state.generate = inference.generate
    app.state.review = inference.review
    app.state.only_describes = None
    app.state.metrics = observability.MetricsCounter()
    app.state.on_trace = None
    conv_graph = graph.ConversationGraph(
        originals=originals,
        revision=revision,
        retrieve_fn=retrieve,
        generate=generate,
        get_review=lambda: app.state.review,
        checked_answer_fn=verify_answer,
    )
    app.state.conv_graph = conv_graph
    busy = Lock()

    def authorize(request: Request):
        request.state.caller = authenticate(request.headers.get("authorization", ""))

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(HTTPException)
    async def error(request, exc):
        status = exc.status_code if isinstance(exc, HTTPException) else 422
        code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 409: "turn_conflict",
                422: "invalid_input", 429: "busy", 503: "model_unavailable"}.get(status, "request_failed")
        observability.record(outcome=code)
        return JSONResponse({"code": code, "message": code.replace("_", " "), "requestId": request.state.request_id},
                            status_code=status)

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/readyz", dependencies=[Depends(authorize)])
    def ready():
        try:
            app.state.model_revision = None
            ready_model = inference.ready()
            if ready_model:
                if isinstance(ready_model, dict):
                    app.state.model_revision = ready_model.get("digest")
                return {"status": "ready"}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            pass
        raise HTTPException(503)

    @app.get("/metrics", dependencies=[Depends(authorize)])
    def metrics():
        return app.state.metrics.snapshot()

    @app.post("/v1/answers", dependencies=[Depends(authorize)], response_model=Answer)
    def answer(question: Question, request: Request):
        pid = question.activePassageId
        if pid and pid not in originals:
            raise HTTPException(404)
        if not pid and retrieve is None:
            raise HTTPException(503)
        if not busy.acquire(blocking=False):
            raise HTTPException(429)

        wants_sse = "text/event-stream" in request.headers.get("accept", "").lower()
        observability.record(locale=question.locale, retrievalMode="selected" if pid else "hybrid")

        def select():
            with observability.stage("retrieveMs"):
                ids = [pid] if pid else retrieve(question.question)[:3]
                evidence = {key: originals[key] for key in ids if key in originals}
                return evidence, {key: item["text"] for key, item in evidence.items()}

        if not wants_sse:
            try:
                evidence, texts = select()
                result = verify_answer(question, evidence, generate(question, texts), revision, app.state.review)
                observability.record(outcome=result.status)
                return result
            except (httpx.HTTPError, OSError, ResponseError, RuntimeError, ValueError):
                raise HTTPException(503) from None
            finally:
                busy.release()

        async def stream():
            try:
                if not pid:
                    yield format_sse(ProgressEvent(stage="retrieving"))
                evidence, texts = await anyio.to_thread.run_sync(select)
                if texts:
                    yield format_sse(ProgressEvent(stage="generating"))
                draft = await anyio.to_thread.run_sync(generate, question, texts)
                if draft_has_quote(evidence, draft):
                    yield format_sse(ProgressEvent(stage="reviewing"))
                result = await anyio.to_thread.run_sync(
                    verify_answer, question, evidence, draft, revision, app.state.review
                )
                observability.record(outcome=result.status)
                yield format_sse(FinalEvent(response=result))
            except (httpx.HTTPError, OSError, ResponseError, RuntimeError, ValueError):
                observability.record(outcome="model_unavailable")
                yield format_sse(ErrorEvent(code="model_unavailable", requestId=request.state.request_id, retryable=True))
            finally:
                busy.release()

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    def authorize_conversation(request: Request):
        authorize(request)
        if isinstance(conv_store, conversations.PostgresConversationStore):
            # Persistent threads reference auth.users. The operator token has no account.
            try:
                UUID(request.state.caller.subject)
            except ValueError:
                raise HTTPException(403) from None

    @app.post("/v1/conversations", dependencies=[Depends(authorize_conversation)], status_code=201,
              response_model=conversations.ConversationSummary)
    def create_conversation(request: Request):
        return conv_store.create(request.state.caller.subject)

    @app.get("/v1/conversations", dependencies=[Depends(authorize_conversation)], response_model=conversations.ConversationList)
    def list_conversations(request: Request, limit: int = 20):
        return conv_store.list_for_user(request.state.caller.subject, limit=limit)

    @app.get("/v1/conversations/{conversation_id}", dependencies=[Depends(authorize_conversation)],
             response_model=conversations.ConversationDetail)
    def get_conversation(conversation_id: UUID, request: Request):
        try:
            return conv_store.get(str(conversation_id), request.state.caller.subject)
        except conversations.ConversationNotFoundError:
            raise HTTPException(404) from None

    @app.delete("/v1/conversations/{conversation_id}", dependencies=[Depends(authorize_conversation)], status_code=204)
    def delete_conversation(conversation_id: UUID, request: Request):
        try:
            conv_store.delete(str(conversation_id), request.state.caller.subject)
        except conversations.ConversationNotFoundError:
            raise HTTPException(404) from None
        conv_graph.purge_thread(str(conversation_id))
        return Response(status_code=204)

    @app.get("/v1/conversations/{conversation_id}/turns/{turn_id}", dependencies=[Depends(authorize_conversation)],
             response_model=TurnResponse)
    def get_turn(conversation_id: UUID, turn_id: UUID, request: Request):
        try:
            persisted = conv_store.get_turn(str(conversation_id), request.state.caller.subject, str(turn_id))
        except conversations.ConversationNotFoundError:
            raise HTTPException(404) from None
        if persisted is None:
            raise HTTPException(404)
        return persisted

    @app.post("/v1/conversations/{conversation_id}/turns", dependencies=[Depends(authorize_conversation)],
              response_model=TurnResponse)
    def post_turn(conversation_id: UUID, chat: ChatRequest, request: Request):
        cid = str(conversation_id)
        tid = str(chat.turnId)
        user_id = request.state.caller.subject
        pid = chat.activePassageId
        if pid and pid not in originals:
            raise HTTPException(404)
        if not pid and retrieve is None:
            raise HTTPException(503)

        observability.record(locale=chat.locale, retrievalMode="selected" if pid else "hybrid")
        req_hash = conversations.request_hash(chat.question, chat.locale, pid)
        try:
            claim = conv_store.claim_turn(cid, user_id, tid, req_hash)
        except conversations.ConversationNotFoundError:
            raise HTTPException(404) from None
        except conversations.TurnConflictError:
            raise HTTPException(409) from None

        if claim.existing_response is not None:
            observability.record(outcome="replayed")
            return claim.existing_response

        if not busy.acquire(blocking=False):
            conv_store.release_turn(cid, user_id, claim.lease_version)
            raise HTTPException(429)

        committed = False
        try:
            final_state = conv_graph.run_turn(
                conversation_id=cid,
                turn_id=tid,
                question=chat.question,
                locale=chat.locale,
                active_passage_id=pid,
                history=claim.history,
            )
            with observability.stage("commitMs"):
                persisted = conv_store.commit_turn(
                    cid, user_id, tid, claim.lease_version, req_hash, chat.question, final_state["answer"]
                )
            committed = True
            observability.record(outcome=final_state["answer"]["status"])
            return persisted
        except conversations.ConversationNotFoundError:
            raise HTTPException(404) from None
        except conversations.StaleLeaseError:
            raise HTTPException(409) from None
        except (httpx.HTTPError, OSError, ResponseError, RuntimeError, ValueError, psycopg.Error):
            raise HTTPException(503) from None
        finally:
            try:
                if not committed:
                    conv_graph.purge_thread(cid)
                    conv_store.release_turn(cid, user_id, claim.lease_version)
            finally:
                busy.release()

    return app
