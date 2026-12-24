"""Offline source checks. Alignment suggestions never grant editorial approval."""
import json
import re
from collections import Counter

from passage_annotations import PILOT, load_pilot
from validate_corpus import BOOKS_DIR


OPENINGS = {
    "子": ("confucius", "The Master"),
    "孔子": ("confucius", "Confucius"),
    "子貢": ("zigong", "Tsze-kung"),
    "曾子": ("zengzi", "The philosopher Tsang"),
    "有子": ("youzi", "The philosopher Yu"),
    "子路": ("zilu", "Tsze-lu"),
    "子夏": ("zixia", "Tsze-hsia"),
    "子游": ("ziyou", "Tsze-yu"),
    "子張": ("zizhang", "Tsze-chang"),
    "顏淵": ("yan-hui", "Yen Yuan"),
    "樊遲": ("fan-chi", "Fan Ch'ih"),
}


def opening(original, translation):
    """Only a parallel opening formula. It cannot assign later or embedded replies."""
    for name, (person, translated) in OPENINGS.items():
        for marker, verb in (("曰", "said"), ("問", "asked")):
            if not original.startswith(name + marker):
                continue
            prefix = translated + " " + verb
            if re.match(r"^(?:\d+\. )?" + re.escape(prefix) + r"\b", translation):
                return dict(speaker=person, chinese=name + marker, english=prefix)
    return None


def source_index():
    corpus = sources()
    labels = json.loads(PILOT.with_name("source-themes.json").read_bytes())
    if labels.keys() != corpus.keys():
        raise ValueError("Theme IDs and source IDs differ")
    records = {}
    for pid, passage in corpus.items():
        label = labels[pid]
        text = passage["original"]["text"]
        translation = legge(passage)
        if not label["quote"] or label["quote"] not in text or not translation["text"].strip():
            raise ValueError(f"{pid}: missing source evidence")
        records[pid] = dict(**label, translationId=translation["id"],
                            opening=opening(text, translation["text"]))
    return records


def sources():
    return {p["id"]: p for path in sorted(BOOKS_DIR.glob("book-*.json"))
            for p in json.loads(path.read_bytes())["passages"]}


def legge(passage):
    matches = [t for t in passage["translations"]
               if t["language"] == "en" and t["translator"] == "James Legge"]
    if len(matches) != 1:
        raise ValueError(f"{passage['id']}: expected one Legge translation")
    return matches[0]


def parallel_turns(pilot):
    """Check ordered, verbatim Legge excerpts against the independently recorded turn roles."""
    corpus = sources()
    anchors = json.loads(PILOT.with_name("legge-turns.json").read_bytes())
    checked = {}
    for row in pilot.passages:
        pid = row.passage_id
        if pid not in anchors:
            continue
        text = legge(corpus[pid])["text"]
        offset = 0
        if len(anchors[pid]) != len(row.turns):
            raise ValueError(f"{pid}: turn count changed")
        for entry, turn in zip(anchors[pid], row.turns):
            excerpt = entry["english"]
            start = text.find(excerpt, offset)
            # A short form like Yu can refer to different people. Resolve it only in context.
            if entry["basis"] == "named" and not any(
                re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", excerpt, re.IGNORECASE)
                for name in pilot.people[turn.speaker]
            ):
                raise ValueError(f"{pid}: no English name for {turn.speaker} at {turn.start}")
            if (entry["basis"] not in {"named", "context", "reported", "anonymous", "narration", "conflict"}
                    # A name written in the Chinese original settles a conflict with the English.
                    or (entry["basis"] == "conflict" and turn.speaker != "unresolved"
                        and turn.attribution != "explicit")
                    or (entry["basis"] == "narration") != (turn.attribution == "narration")
                    or not any(ch.isalpha() for ch in excerpt) or start < 0 or entry["start"] != turn.start
                    or entry["speaker"] != turn.speaker or entry["addressee"] != turn.addressee
                    or (entry["basis"] == "reported") != (turn.attribution == "reported")
                    or (entry["basis"] == "anonymous") != (turn.attribution == "anonymous")
                    or entry.get("reportedSpeaker") != turn.reported_speaker):
                raise ValueError(f"{pid}: recheck attribution at {turn.start} against Legge")
            offset = start + len(excerpt)
        checked[pid] = anchors[pid]
    return checked


if __name__ == "__main__":
    index = source_index()
    pilot = load_pilot()
    aligned = parallel_turns(pilot)
    if aligned.keys() != index.keys():
        raise ValueError("Full corpus audit requires parallel evidence for every source passage")
    for row in pilot.passages:
        if index[row.passage_id]["theme"] not in row.themes:
            raise ValueError(f"{row.passage_id}: missing source topic")
    bases = Counter(entry["basis"] for group in aligned.values() for entry in group)
    blocked = [row.passage_id for row in pilot.passages if any(t.speaker == "unresolved" for t in row.turns)]
    print(f"{len(index)} topic excerpts, {sum(bool(r['opening']) for r in index.values())} paired openings")
    print(f"{len(aligned)} aligned passages, {sum(map(len, aligned.values()))} aligned segments including narration")
    print("Legge evidence:", dict(bases))
    print("Unresolved speakers:", ", ".join(blocked) or "none")
    print(f"{sum(r.review_status == 'approved' for r in pilot.passages)} editorial approvals")
