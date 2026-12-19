"""Private passage questions for a single local operator."""
import hashlib
import json
import os
import re
import secrets
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from ollama import ResponseError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.exceptions import HTTPException

from . import inference


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=500)
    locale: Literal["en", "zh"]
    activePassageId: str | None = Field(default=None, pattern=r"^analects\.[0-9]{2}\.[0-9]{2}$")


class Citation(BaseModel):
    documentId: str
    passageId: str
    passagePath: str
    sourceTitle: str
    sourceUrl: str
    locator: str
    contentHash: str
    quote: str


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


def load_originals():
    originals = {}
    for path in sorted(Path("content/books/analects").glob("book-*.json")):
        for passage in json.loads(path.read_bytes())["passages"]:
            originals[passage["id"]] = passage["original"]
    if not originals:
        raise RuntimeError("Start the API from the repository root")
    revision = hashlib.sha256(json.dumps(originals, sort_keys=True).encode()).hexdigest()
    return originals, revision


def checked_answer(question, evidence, draft, revision):
    pid = draft.passageId if draft else None
    original = evidence.get(pid)
    if (not original or draft.status != "answered" or not draft.explanation
            or len(re.findall(r"[一-鿿]", draft.quote)) < 2 or draft.quote not in original["text"]):
        notice = ("I couldn't verify an answer from the available passages." if question.locale == "en"
                  else "無法根據現有章節核實答案。")
        return Answer(status="insufficient_evidence", corpusRevision=revision, citations=[],
                      sections=[Section(kind="notice", text=notice, generated=False, citationIds=[])])

    source = original["source"]
    citation = Citation(documentId=f"{pid}.original#whole", passageId=pid,
                        passagePath=f"/{question.locale}/passage/{pid}", sourceTitle=source["title"],
                        sourceUrl=source["url"], locator=source["citation"],
                        contentHash=hashlib.sha256(original["text"].encode()).hexdigest(), quote=draft.quote)
    section = Section(kind="interpretation", text=draft.explanation, generated=True,
                      citationIds=[citation.documentId])
    return Answer(status="answered", corpusRevision=revision, sections=[section], citations=[citation])


def create_app(retrieve=None):
    token = os.getenv("MUSHROOM_ZI_API_TOKEN", "")
    if len(token) < 32 or not token.isascii() or any(c.isspace() for c in token):
        raise RuntimeError("Set a private MUSHROOM_ZI_API_TOKEN of at least 32 ASCII characters")
    originals, revision = load_originals()
    app = FastAPI(title="Mushroom Zi private inference", version="0.1.0", docs_url=None, redoc_url=None)
    app.state.generate = inference.generate
    busy = Lock()

    def authorize(request: Request):
        value = request.headers.get("authorization", "")
        if not secrets.compare_digest(value.encode(), f"Bearer {token}".encode()):
            raise HTTPException(401, "unauthorized")

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(HTTPException)
    async def error(request, exc):
        status = exc.status_code if isinstance(exc, HTTPException) else 422
        code = {401: "unauthorized", 404: "not_found", 422: "invalid_input",
                429: "busy", 503: "model_unavailable"}.get(status, "request_failed")
        return JSONResponse({"code": code, "message": code.replace("_", " "), "requestId": str(uuid4())},
                            status_code=status)

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/readyz", dependencies=[Depends(authorize)])
    def ready():
        try:
            if inference.ready():
                return {"status": "ready"}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            pass
        raise HTTPException(503)

    @app.post("/v1/answers", dependencies=[Depends(authorize)])
    def answer(question: Question) -> Answer:
        pid = question.activePassageId
        if pid and pid not in originals:
            raise HTTPException(404)
        if not pid and retrieve is None:
            raise HTTPException(503)
        if not busy.acquire(blocking=False):
            raise HTTPException(429)
        try:
            ids = [pid] if pid else retrieve(question.question)[:3]
            evidence = {key: originals[key] for key in ids if key in originals}
            if not evidence:
                return checked_answer(question, evidence, None, revision)
            texts = {key: item["text"] for key, item in evidence.items()}
            try:
                draft = inference.Draft.model_validate(app.state.generate(question, texts))
            except (ValidationError, json.JSONDecodeError):
                draft = None
        except (httpx.HTTPError, OSError, ResponseError, RuntimeError, ValueError):
            raise HTTPException(503) from None
        finally:
            busy.release()
        return checked_answer(question, evidence, draft, revision)

    return app
