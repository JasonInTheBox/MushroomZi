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


class Turn(CorpusModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    speaker: SourceId
    addressee: SourceId | None
    attribution: Literal["explicit", "contextual", "reported"]
    marker: NonBlank
    text: NonBlank


class Annotation(CorpusModel):
    passage_id: NonBlank
    original_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    review_status: Literal["draft", "approved", "needs_revision"]
    reviewed_by: NonBlank | None = None
    reviewed_at: NonBlank | None = None
    review_note: NonBlank | None = None
    themes: list[SourceId] = Field(min_length=1)
    teaching: Bilingual
    application: Bilingual
    question: Bilingual
    related: list[NonBlank]
    turns: list[Turn] = Field(min_length=1)
    note: NonBlank | None = None


class Pilot(CorpusModel):
    schema_version: Literal[1]
    origin: Literal["ai-generated"]
    people: dict[SourceId, list[NonBlank]]
    passages: list[Annotation] = Field(min_length=1)


def load_pilot(path=PILOT):
    pilot = Pilot.model_validate_json(path.read_bytes())
    originals = {p["id"]: p["original"]["text"] for f in BOOKS_DIR.glob("book-*.json")
                 for p in json.loads(f.read_bytes())["passages"]}
    # Resolve the longest name first so 子 cannot silently stand in for 子貢.
    names = {}
    for person, aliases in pilot.people.items():
        for alias in aliases:
            if alias in names:
                raise ValueError(f"ambiguous alias: {alias}")
            names[alias] = person
    seen = set()
    for row in pilot.passages:
        pid = row.passage_id
        if pid in seen or pid not in originals:
            raise ValueError(f"{pid}: duplicate or unknown passage")
        seen.add(pid)
        text = originals[pid]
        if hashlib.sha256(text.encode()).hexdigest() != row.original_sha256:
            raise ValueError(f"{pid}: source text changed")
        if row.review_status == "approved" and not (row.reviewed_by and row.reviewed_at):
            raise ValueError(f"{pid}: approved annotation requires reviewedBy and reviewedAt")
        if row.review_status == "draft" and (row.reviewed_by or row.reviewed_at):
            raise ValueError(f"{pid}: draft annotation must not carry review approval metadata")
        if pid in row.related or not set(row.related) <= originals.keys():
            raise ValueError(f"{pid}: invalid related passage")
        if len(set(row.themes)) != len(row.themes) or len(set(row.related)) != len(row.related):
            raise ValueError(f"{pid}: duplicate theme or relationship")
        previous = 0
        for turn in row.turns:
            if not pilot.people.get(turn.speaker) or (turn.addressee and not pilot.people.get(turn.addressee)):
                raise ValueError(f"{pid}: unknown participant")
            if (not previous <= turn.start < turn.end <= len(text)
                    or text[turn.start:turn.end] != turn.text or not turn.text.startswith(turn.marker)):
                raise ValueError(f"{pid}: invalid source span")
            if turn.attribution == "explicit":
                alias = max((name for name in names if turn.text.startswith(name)), key=len, default="")
                if names.get(alias) != turn.speaker or not turn.marker.startswith(alias):
                    raise ValueError(f"{pid}: missing speaker marker")
            previous = turn.end
    return pilot


if __name__ == "__main__":
    data = load_pilot()
    print(f"Validated {len(data.passages)} drafts and {sum(len(p.turns) for p in data.passages)} turns.")
