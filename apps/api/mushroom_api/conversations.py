"""Owner-scoped conversation transcripts, lease fencing, and bounded follow-up context."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import json
from threading import Lock
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
import psycopg
from psycopg.types.json import Jsonb


MAX_HISTORY_TURNS = 3
DEFAULT_LEASE_SECONDS = 120.0


class Citation(BaseModel):
    documentId: str
    passageId: str
    passagePath: str
    sourceTitle: str
    sourceUrl: str
    locator: str
    contentHash: str
    quote: str


class ConversationSummary(BaseModel):
    id: str
    updatedAt: str


class MessageRecord(BaseModel):
    id: str
    turnId: str
    sequence: int
    role: Literal["user", "assistant"]
    status: Literal["committed", "answered", "insufficient_evidence", "failed"]
    text: str
    citations: list[Citation]


class ConversationDetail(BaseModel):
    id: str
    updatedAt: str
    messages: list[MessageRecord]


class ConversationList(BaseModel):
    conversations: list[ConversationSummary]


class TurnConflictError(Exception):
    """Raised when a turn ID is reused with a different payload or another turn holds the lease."""


class ConversationNotFoundError(Exception):
    """Raised when a conversation is missing, deleted, or owned by another user."""


class StaleLeaseError(Exception):
    """Raised when a lease version no longer matches at commit time."""


def request_hash(question: str, locale: str, active_passage_id: str | None) -> str:
    canonical = json.dumps(
        {"question": question, "locale": locale, "activePassageId": active_passage_id},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_followup_query(question: str, questions: list[str]) -> str:
    """Attach bounded recent user turns so retrieval resolves short follow-ups without unbounded growth."""
    recent_users = questions[-MAX_HISTORY_TURNS:]
    if not recent_users:
        return question
    return " | ".join([*recent_users, question])


@dataclass
class _Thread:
    id: str
    user_id: str
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None
    active_turn_id: str | None = None
    lease_until: datetime | None = None
    lease_version: int = 0
    messages: list[MessageRecord] = field(default_factory=list)
    turn_hashes: dict[str, str] = field(default_factory=dict)
    turn_responses: dict[str, dict] = field(default_factory=dict)


@dataclass(frozen=True)
class ClaimResult:
    existing_response: dict | None
    lease_version: int
    history: list[MessageRecord]


class InMemoryConversationStore:
    """Thread-safe in-memory conversation store enforcing ownership, idempotency, and lease fencing."""

    def __init__(self, lease_seconds: float = DEFAULT_LEASE_SECONDS):
        self._lock = Lock()
        self._threads: dict[str, _Thread] = {}
        self._lease_seconds = lease_seconds

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _iso(dt: datetime) -> str:
        return dt.isoformat().replace("+00:00", "Z")

    def _get_owned(self, conversation_id: str, user_id: str) -> _Thread:
        thread = self._threads.get(conversation_id)
        if thread is None or thread.deleted_at is not None or thread.user_id != user_id:
            raise ConversationNotFoundError(conversation_id)
        return thread

    def create(self, user_id: str) -> ConversationSummary:
        now = self._now()
        cid = str(uuid4())
        thread = _Thread(id=cid, user_id=user_id, created_at=now, updated_at=now)
        with self._lock:
            self._threads[cid] = thread
        return ConversationSummary(id=cid, updatedAt=self._iso(now))

    def list_for_user(self, user_id: str, limit: int = 20) -> ConversationList:
        bounded = max(1, min(limit, 50))
        with self._lock:
            owned = [
                t for t in self._threads.values()
                if t.user_id == user_id and t.deleted_at is None
            ]
            owned.sort(key=lambda t: (t.updated_at, t.id), reverse=True)
            return ConversationList(
                conversations=[ConversationSummary(id=t.id, updatedAt=self._iso(t.updated_at)) for t in owned[:bounded]]
            )

    def get(self, conversation_id: str, user_id: str) -> ConversationDetail:
        with self._lock:
            thread = self._get_owned(conversation_id, user_id)
            return ConversationDetail(
                id=thread.id,
                updatedAt=self._iso(thread.updated_at),
                messages=list(thread.messages),
            )

    def delete(self, conversation_id: str, user_id: str) -> None:
        with self._lock:
            thread = self._get_owned(conversation_id, user_id)
            thread.deleted_at = self._now()
            thread.active_turn_id = None
            thread.lease_until = None
            thread.lease_version += 1

    def get_turn(self, conversation_id: str, user_id: str, turn_id: str) -> dict | None:
        with self._lock:
            thread = self._get_owned(conversation_id, user_id)
            return thread.turn_responses.get(turn_id)

    def claim_turn(self, conversation_id: str, user_id: str, turn_id: str, req_hash: str) -> ClaimResult:
        now = self._now()
        with self._lock:
            thread = self._get_owned(conversation_id, user_id)
            if turn_id in thread.turn_responses:
                if thread.turn_hashes.get(turn_id) != req_hash:
                    raise TurnConflictError("turnId reused with a different request")
                return ClaimResult(
                    existing_response=thread.turn_responses[turn_id],
                    lease_version=thread.lease_version,
                    history=list(thread.messages),
                )
            if thread.active_turn_id is not None and thread.lease_until is not None and now < thread.lease_until:
                raise TurnConflictError("another turn is in progress")
            thread.active_turn_id = turn_id
            thread.lease_until = now + timedelta(seconds=self._lease_seconds)
            thread.lease_version += 1
            return ClaimResult(
                existing_response=None,
                lease_version=thread.lease_version,
                history=list(thread.messages),
            )

    def release_turn(self, conversation_id: str, user_id: str, lease_version: int) -> None:
        with self._lock:
            thread = self._threads.get(conversation_id)
            if thread and thread.user_id == user_id and thread.lease_version == lease_version:
                thread.active_turn_id = None
                thread.lease_until = None

    def commit_turn(
        self,
        conversation_id: str,
        user_id: str,
        turn_id: str,
        lease_version: int,
        req_hash: str,
        question_text: str,
        answer_payload: dict,
    ) -> dict:
        now = self._now()
        with self._lock:
            thread = self._get_owned(conversation_id, user_id)
            if thread.lease_version != lease_version or thread.active_turn_id != turn_id:
                raise StaleLeaseError("lease version no longer active")
            next_seq = len(thread.messages) + 1
            user_msg = MessageRecord(
                id=str(uuid4()),
                turnId=turn_id,
                sequence=next_seq,
                role="user",
                status="committed",
                text=question_text,
                citations=[],
            )
            assistant_text = "\n\n".join(s["text"] for s in answer_payload.get("sections", []))
            assistant_msg = MessageRecord(
                id=str(uuid4()),
                turnId=turn_id,
                sequence=next_seq + 1,
                role="assistant",
                status=answer_payload["status"],
                text=assistant_text,
                citations=list(answer_payload.get("citations", [])),
            )
            thread.messages.extend([user_msg, assistant_msg])
            thread.turn_hashes[turn_id] = req_hash
            persisted = {"turnId": turn_id, **answer_payload}
            thread.turn_responses[turn_id] = persisted
            thread.active_turn_id = None
            thread.lease_until = None
            thread.updated_at = now
            return persisted


class PostgresConversationStore:
    """PostgreSQL-backed conversation store using row locks and monotonic lease versions."""

    def __init__(self, database_url: str, corpus_revision: str = "", lease_seconds: float = DEFAULT_LEASE_SECONDS):
        self._database_url = database_url
        self._corpus_revision = corpus_revision
        self._lease_seconds = lease_seconds

    @staticmethod
    def _iso(dt: datetime) -> str:
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    def _connect(self):
        return psycopg.connect(self._database_url, autocommit=False)

    def _reconstruct_turn(self, turn_id: str, status: str, body: str | None, citations: list[dict]) -> dict:
        is_answered = status == "answered"
        return {
            "turnId": turn_id,
            "status": status,
            "corpusRevision": self._corpus_revision,
            "sections": [{
                "kind": "interpretation" if is_answered else "notice",
                "text": body or "",
                "generated": is_answered,
                "citationIds": [c["documentId"] for c in citations if "documentId" in c] if is_answered else [],
            }],
            "citations": citations if is_answered else [],
        }

    @staticmethod
    def _load_messages(cur, conversation_id: str) -> list[MessageRecord]:
        cur.execute(
            """
            SELECT id, turn_id, sequence, role, status, body, citations
            FROM public.messages
            WHERE conversation_id = %s
            ORDER BY sequence ASC
            """,
            (conversation_id,),
        )
        return [
            MessageRecord(
                id=str(row[0]),
                turnId=str(row[1]),
                sequence=row[2],
                role=row[3],
                status=row[4],
                text=row[5] or "",
                citations=list(row[6] or []),
            )
            for row in cur.fetchall()
        ]

    def create(self, user_id: str) -> ConversationSummary:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.conversations (user_id)
                VALUES (%s)
                RETURNING id, updated_at
                """,
                (user_id,),
            )
            cid, updated_at = cur.fetchone()
            conn.commit()
            return ConversationSummary(id=str(cid), updatedAt=self._iso(updated_at))

    def list_for_user(self, user_id: str, limit: int = 20) -> ConversationList:
        bounded = max(1, min(limit, 50))
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, updated_at
                FROM public.conversations
                WHERE user_id = %s AND deleted_at IS NULL
                ORDER BY updated_at DESC, id DESC
                LIMIT %s
                """,
                (user_id, bounded),
            )
            rows = cur.fetchall()
            return ConversationList(
                conversations=[ConversationSummary(id=str(r[0]), updatedAt=self._iso(r[1])) for r in rows]
            )

    def get(self, conversation_id: str, user_id: str) -> ConversationDetail:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, updated_at
                FROM public.conversations
                WHERE id = %s AND user_id = %s AND deleted_at IS NULL
                """,
                (conversation_id, user_id),
            )
            row = cur.fetchone()
            if row is None:
                raise ConversationNotFoundError(conversation_id)
            messages = self._load_messages(cur, conversation_id)
            return ConversationDetail(id=str(row[0]), updatedAt=self._iso(row[1]), messages=messages)

    def delete(self, conversation_id: str, user_id: str) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.conversations
                SET deleted_at = now(), active_turn_id = NULL, lease_until = NULL,
                    lease_version = lease_version + 1
                WHERE id = %s AND user_id = %s AND deleted_at IS NULL
                RETURNING id
                """,
                (conversation_id, user_id),
            )
            if cur.fetchone() is None:
                raise ConversationNotFoundError(conversation_id)
            conn.commit()

    def get_turn(self, conversation_id: str, user_id: str, turn_id: str) -> dict | None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT 1 FROM public.conversations
                WHERE id = %s AND user_id = %s AND deleted_at IS NULL
                """,
                (conversation_id, user_id),
            )
            if cur.fetchone() is None:
                raise ConversationNotFoundError(conversation_id)
            cur.execute(
                """
                SELECT status, body, citations
                FROM public.messages
                WHERE conversation_id = %s AND turn_id = %s AND role = 'assistant'
                """,
                (conversation_id, turn_id),
            )
            row = cur.fetchone()
            if row is None:
                return None
            return self._reconstruct_turn(turn_id, row[0], row[1], list(row[2] or []))

    def claim_turn(self, conversation_id: str, user_id: str, turn_id: str, req_hash: str) -> ClaimResult:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT active_turn_id, lease_until, lease_version, now()
                FROM public.conversations
                WHERE id = %s AND user_id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (conversation_id, user_id),
            )
            row = cur.fetchone()
            if row is None:
                raise ConversationNotFoundError(conversation_id)
            active_turn_id, lease_until, lease_version, db_now = row

            cur.execute(
                """
                SELECT role, status, body, request_hash, citations
                FROM public.messages
                WHERE conversation_id = %s AND turn_id = %s
                """,
                (conversation_id, turn_id),
            )
            existing = {r[0]: r for r in cur.fetchall()}
            if existing:
                user_row = existing.get("user")
                asst_row = existing.get("assistant")
                if user_row is None or user_row[3] != req_hash or asst_row is None:
                    raise TurnConflictError("turnId reused with a different request")
                history = self._load_messages(cur, conversation_id)
                return ClaimResult(
                    existing_response=self._reconstruct_turn(turn_id, asst_row[1], asst_row[2], list(asst_row[4] or [])),
                    lease_version=lease_version,
                    history=history,
                )

            if active_turn_id is not None and lease_until is not None and db_now < lease_until:
                raise TurnConflictError("another turn is in progress")

            cur.execute(
                """
                UPDATE public.conversations
                SET active_turn_id = %s,
                    lease_until = now() + make_interval(secs => %s),
                    lease_version = lease_version + 1
                WHERE id = %s
                RETURNING lease_version
                """,
                (turn_id, self._lease_seconds, conversation_id),
            )
            new_version = cur.fetchone()[0]
            history = self._load_messages(cur, conversation_id)
            conn.commit()
            return ClaimResult(existing_response=None, lease_version=new_version, history=history)

    def release_turn(self, conversation_id: str, user_id: str, lease_version: int) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.conversations
                SET active_turn_id = NULL, lease_until = NULL
                WHERE id = %s AND user_id = %s AND lease_version = %s
                """,
                (conversation_id, user_id, lease_version),
            )
            conn.commit()

    def commit_turn(
        self,
        conversation_id: str,
        user_id: str,
        turn_id: str,
        lease_version: int,
        req_hash: str,
        question_text: str,
        answer_payload: dict,
    ) -> dict:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT active_turn_id, lease_version
                FROM public.conversations
                WHERE id = %s AND user_id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (conversation_id, user_id),
            )
            row = cur.fetchone()
            if row is None:
                raise ConversationNotFoundError(conversation_id)
            if str(row[0]) != turn_id or row[1] != lease_version:
                raise StaleLeaseError("lease version no longer active")

            cur.execute(
                "SELECT COALESCE(MAX(sequence), 0) + 1 FROM public.messages WHERE conversation_id = %s",
                (conversation_id,),
            )
            next_seq = cur.fetchone()[0]
            assistant_text = "\n\n".join(s["text"] for s in answer_payload.get("sections", []))
            citations = list(answer_payload.get("citations", []))

            cur.execute(
                """
                INSERT INTO public.messages (conversation_id, turn_id, sequence, role, status, body, request_hash, citations)
                VALUES
                    (%s, %s, %s, 'user', 'committed', %s, %s, '[]'::jsonb),
                    (%s, %s, %s, 'assistant', %s, %s, NULL, %s)
                """,
                (
                    conversation_id, turn_id, next_seq, question_text, req_hash,
                    conversation_id, turn_id, next_seq + 1, answer_payload["status"], assistant_text, Jsonb(citations),
                ),
            )
            cur.execute(
                """
                UPDATE public.conversations
                SET active_turn_id = NULL, lease_until = NULL, updated_at = now()
                WHERE id = %s
                """,
                (conversation_id,),
            )
            conn.commit()
            return {"turnId": turn_id, **answer_payload}
