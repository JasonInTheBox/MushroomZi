"""LangGraph conversational turn workflow with bounded compression and SQL checkpoint reconciliation."""
import json
from typing import Callable, TypedDict
from threading import Lock

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from .conversations import MAX_HISTORY_TURNS, MessageRecord, build_followup_query
from . import inference


MAX_SUMMARY_CHARS = 400


class TurnState(TypedDict):
    conversation_id: str
    turn_id: str
    question: str
    locale: str
    active_passage_id: str | None
    completed_sequence: int
    rebuilt_from_transcript: bool
    summary: str
    recent: list[dict[str, str]]
    rewritten_query: str
    evidence_ids: list[str]
    answer: dict | None


def compress_history(history: list[MessageRecord]) -> tuple[str, list[dict[str, str]]]:
    """Bound context separately from the evidence and the current question."""
    recent = history[-2 * MAX_HISTORY_TURNS:]
    older = history[:-2 * MAX_HISTORY_TURNS]
    summary = " ; ".join(m.text for m in older if m.role == "user")[-MAX_SUMMARY_CHARS:]
    return summary, [{"role": m.role, "text": m.text[:400]} for m in recent]


class ConversationGraph:
    """Checkpointed LangGraph runner that reconciles stale/missing checkpoints against SQL transcripts."""

    def __init__(
        self,
        originals: dict,
        revision: str,
        retrieve_fn: Callable[[str], list[str]] | None,
        get_generate: Callable[[], Callable],
        get_review: Callable[[], Callable],
        checked_answer_fn: Callable,
        checkpointer: MemorySaver | None = None,
    ):
        self._originals = originals
        self._revision = revision
        self._retrieve_fn = retrieve_fn
        self._get_generate = get_generate
        self._get_review = get_review
        self._checked_answer_fn = checked_answer_fn
        self.checkpointer = checkpointer or MemorySaver()
        self._graph = self._build()
        self._lock = Lock()
        self._running = set()
        self._purge_pending = set()

    def _build(self):
        builder = StateGraph(TurnState)

        def rewrite(state: TurnState) -> dict:
            if state["active_passage_id"]:
                return {"rewritten_query": state["question"]}
            questions = [m["text"] for m in state["recent"] if m["role"] == "user"]
            return {"rewritten_query": build_followup_query(state["question"], questions)}

        def retrieve(state: TurnState) -> dict:
            pid = state["active_passage_id"]
            if pid:
                ids = [pid] if pid in self._originals else []
            else:
                ids = [key for key in self._retrieve_fn(state["rewritten_query"])[:3] if key in self._originals]
            return {"evidence_ids": ids}

        def generate_and_verify(state: TurnState) -> dict:
            evidence = {key: self._originals[key] for key in state["evidence_ids"] if key in self._originals}
            texts = {key: item["text"] for key, item in evidence.items()}

            req = inference.Prompt(state["question"], state["locale"], state["active_passage_id"],
                                   state["summary"], state["recent"])
            generate = self._get_generate()
            review = self._get_review()
            try:
                draft = inference.Draft.model_validate(generate(req, texts)) if texts else None
                result = self._checked_answer_fn(req, evidence, draft, self._revision, review)
            except (ValidationError, json.JSONDecodeError):
                result = self._checked_answer_fn(req, evidence, None, self._revision, review)
            return {
                "answer": result.model_dump(),
                "completed_sequence": state["completed_sequence"] + 2,
            }

        builder.add_node("rewrite", rewrite)
        builder.add_node("retrieve", retrieve)
        builder.add_node("generate_and_verify", generate_and_verify)
        builder.add_edge(START, "rewrite")
        builder.add_edge("rewrite", "retrieve")
        builder.add_edge("retrieve", "generate_and_verify")
        builder.add_edge("generate_and_verify", END)
        return builder.compile(checkpointer=self.checkpointer)

    def purge_thread(self, conversation_id: str) -> None:
        with self._lock:
            if conversation_id in self._running:
                self._purge_pending.add(conversation_id)
            else:
                self.checkpointer.delete_thread(conversation_id)

    def run_turn(
        self,
        conversation_id: str,
        turn_id: str,
        question: str,
        locale: str,
        active_passage_id: str | None,
        history: list[MessageRecord],
    ) -> dict:
        config = {"configurable": {"thread_id": conversation_id}}
        committed_seq = history[-1].sequence if history else 0
        # A checkpoint may precede a failed SQL commit. Never trust it for message content.
        summary, recent = compress_history(history)
        initial: TurnState = {
            "conversation_id": conversation_id,
            "turn_id": turn_id,
            "question": question,
            "locale": locale,
            "active_passage_id": active_passage_id,
            "completed_sequence": committed_seq,
            "rebuilt_from_transcript": True,
            "summary": summary,
            "recent": recent,
            "rewritten_query": "",
            "evidence_ids": [],
            "answer": None,
        }
        with self._lock:
            self._running.add(conversation_id)
        try:
            values = self._graph.get_state(config).values
            initial["rebuilt_from_transcript"] = values.get("completed_sequence") != committed_seq
            return self._graph.invoke(initial, config=config)
        finally:
            # MemorySaver can write checkpoints until invoke finishes, even after DELETE.
            with self._lock:
                self._running.discard(conversation_id)
                if conversation_id in self._purge_pending:
                    self.checkpointer.delete_thread(conversation_id)
                    self._purge_pending.discard(conversation_id)
