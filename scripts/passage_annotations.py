"""Validate local, draft-only search annotations against their exact source edition."""
import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import Field

from corpus_models import CorpusModel, NonBlank, SourceId
from validate_corpus import BOOKS_DIR

PILOT = BOOKS_DIR.parents[1] / "annotations" / "analects-pilot.json"


class Bilingual(CorpusModel):
    en: NonBlank
    zh: NonBlank


class Focus(CorpusModel):
    event: Bilingual
    subject: SourceId | None = None
    subject_title: NonBlank | None = None
    evidence: list[NonBlank] = Field(min_length=1)


class Turn(CorpusModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    speaker: SourceId
    addressee: SourceId | None
    attribution: Literal["explicit", "contextual", "reported", "anonymous", "narration"]
    reported_speaker: SourceId | None = None
    embedded_quote: NonBlank | None = None
    marker: NonBlank
    text: NonBlank


class Annotation(CorpusModel):
    passage_id: NonBlank
    original_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    review_status: Literal["draft", "approved", "needs_revision"]
    reviewed_by: NonBlank | None = None
    reviewed_at: NonBlank | None = None
    review_note: NonBlank | None = None
    approved_sha256: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    themes: list[SourceId] = Field(min_length=1)
    teaching: Bilingual | None = None
    focus: Focus | None = None
    application: Bilingual | None = None
    question: Bilingual | None = None
    related: list[NonBlank]
    turns: list[Turn] = Field(min_length=1)
    note: NonBlank | None = None


class Pilot(CorpusModel):
    schema_version: Literal[1]
    origin: Literal["ai-generated"]
    people: dict[SourceId, list[NonBlank]]
    passages: list[Annotation] = Field(min_length=1)


def content_sha256(row):
    """Digest what a reviewer approves. mushroom_api.approved_content_sha256 must match."""
    review = {"reviewStatus", "reviewedBy", "reviewedAt", "reviewNote", "approvedSha256"}
    content = {key: value for key, value in row.items() if key not in review}
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def load_pilot(path=PILOT):
    """Load annotations. An approval lapses to needs_revision when its content changes."""
    data = path.read_bytes()
    pilot = Pilot.model_validate_json(data)
    originals = {p["id"]: p["original"]["text"] for f in BOOKS_DIR.glob("book-*.json")
                 for p in json.loads(f.read_bytes())["passages"]}
    # Resolve the longest name first so 子 cannot silently stand in for 子貢.
    names = {}
    for person, aliases in pilot.people.items():
        for alias in aliases:
            if alias.casefold() in names:
                raise ValueError(f"ambiguous alias: {alias}")
            names[alias.casefold()] = person
    seen = set()
    for row in pilot.passages:
        pid = row.passage_id
        if pid in seen or pid not in originals:
            raise ValueError(f"{pid}: duplicate or unknown passage")
        seen.add(pid)
        text = originals[pid]
        if hashlib.sha256(text.encode()).hexdigest() != row.original_sha256:
            raise ValueError(f"{pid}: source text changed")
        if row.focus:
            subject = row.focus.subject
            title = row.focus.subject_title
            if title and (subject not in pilot.people or not any(title in s for s in row.focus.evidence)):
                raise ValueError(f"{pid}: contextual title requires a known subject and quoted evidence")
            if subject and not title and not any(a in text for a in pilot.people.get(subject, []) if len(a) > 1):
                raise ValueError(f"{pid}: subject missing from source")
            if (len(set(row.focus.evidence)) != len(row.focus.evidence)
                    or any(len(span) < 2 or span not in text for span in row.focus.evidence)):
                raise ValueError(f"{pid}: invalid focus evidence")
        if row.review_status == "approved" and not (row.reviewed_by and row.reviewed_at):
            raise ValueError(f"{pid}: approved annotation requires reviewedBy and reviewedAt")
        if row.review_status == "approved" and not row.teaching:
            raise ValueError(f"{pid}: supply a reviewed teaching before approval")
        if row.review_status == "draft" and (row.reviewed_by or row.reviewed_at):
            raise ValueError(f"{pid}: draft annotation must not carry review approval metadata")
        if pid in row.related or not set(row.related) <= originals.keys():
            raise ValueError(f"{pid}: invalid related passage")
        if len(set(row.themes)) != len(row.themes) or len(set(row.related)) != len(row.related):
            raise ValueError(f"{pid}: duplicate theme or relationship")
        previous = 0
        for turn in row.turns:
            if turn.speaker == "unresolved" and row.review_status == "approved":
                raise ValueError(f"{pid}: unresolved speaker needs review before approval")
            if not pilot.people.get(turn.speaker) or (turn.addressee and not pilot.people.get(turn.addressee)):
                raise ValueError(f"{pid}: unknown participant")
            if (not previous <= turn.start < turn.end <= len(text)
                    or text[turn.start:turn.end] != turn.text or not turn.text.startswith(turn.marker)):
                raise ValueError(f"{pid}: invalid source span")
            if turn.embedded_quote and turn.embedded_quote not in turn.text[len(turn.marker):]:
                raise ValueError(f"{pid}: embedded quote missing from turn")
            if turn.attribution == "reported":
                body = turn.text[len(turn.marker):]
                # In 2.5 the Master quotes his own earlier answer in the first person.
                self_report = turn.reported_speaker == turn.speaker and "我對曰" in body
                named_report = any(
                    name + "曰" in body
                    for name in pilot.people.get(turn.reported_speaker, [])
                )
                master_report = turn.reported_speaker == "confucius" and any(
                    cue in body for cue in ("子云。", "吾聞諸夫子：")
                )
                if not (self_report or named_report or master_report):
                    raise ValueError(f"{pid}: missing reported speaker marker")
            elif turn.reported_speaker:
                raise ValueError(f"{pid}: unexpected reported speaker")
            if turn.attribution == "anonymous":
                if turn.speaker != "unnamed-questioner" or not turn.marker.startswith(
                    ("或謂", "或問", "或曰", "或對曰", "人曰")
                ):
                    raise ValueError(f"{pid}: unsupported anonymous attribution")
            if (turn.attribution == "narration") != (turn.speaker == "narrator") or (
                turn.attribution == "narration" and turn.addressee
            ):
                raise ValueError(f"{pid}: narration cannot have a named speaker or listener")
            if turn.attribution in {"explicit", "reported"}:
                alias = max((name for name in names if turn.text.startswith(name)), key=len, default="")
                if names.get(alias) != turn.speaker or not turn.marker.startswith(alias):
                    raise ValueError(f"{pid}: missing speaker marker")
            previous = turn.end
    for row, raw in zip(pilot.passages, json.loads(data)["passages"]):
        if row.review_status == "approved" and row.approved_sha256 != content_sha256(raw):
            row.review_status = "needs_revision"
    return pilot


if __name__ == "__main__":
    data = load_pilot()
    print(f"Validated {len(data.passages)} annotations and {sum(len(p.turns) for p in data.passages)} segments.")
