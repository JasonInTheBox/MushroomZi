"""Scaffold schema-valid draft annotations across all 502 Analects passages (Phase 9A.5)."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from passage_annotations import PILOT, load_pilot
from source_evidence import source_index
from validate_corpus import BOOKS_DIR

BASE_PEOPLE = {
    "confucius": ["孔子", "Confucius", "The Master", "子"],
    "zigong": ["子貢", "Zigong", "Tsze-kung", "端木賜"],
    "zengzi": ["曾子", "Zengzi", "曾參"],
    "youzi": ["有子", "Youzi"],
    "yan-hui": ["顏淵", "顏回", "Yan Hui"],
    "fan-chi": ["樊遲", "Fan Chi"],
    "zixia": ["子夏", "Zixia"],
    "zilu": ["子路", "季路", "Zilu"],
    "zizhang": ["子張", "Zizhang"],
    "ziyou": ["子游", "Ziyou"],
    "ran-you": ["冉有", "冉求", "Ran You"],
    "zhonggong": ["仲弓", "Zhonggong"],
    "zai-yu": ["宰予", "Zai Yu"],
    "ji-kangzi": ["季康子", "Ji Kangzi"],
    "meng-yizi": ["孟懿子", "Meng Yizi"],
    "disciples": ["門人", "disciples"],
    "unresolved": ["unresolved"],
}

SPEECH_RE = re.compile(r"(?:^|(?<=[。、，,\s]))([一-鿿]{0,3}?)(?:問|對)?曰")


def _alias_lookup(people: dict[str, list[str]]) -> dict[str, str]:
    lookup = {}
    for person_id, aliases in people.items():
        for alias in aliases:
            lookup[alias] = person_id
    return lookup


def extract_draft_turns(text: str, alias_map: dict[str, str]) -> list[dict]:
    """Deterministically segment Classical Chinese text into non-overlapping draft turn spans."""
    matches = []
    for match in SPEECH_RE.finditer(text):
        raw_name = match.group(1)
        if raw_name in {"不", "雖", "或"} or "謂" in raw_name:
            continue
        matches.append(match)

    if not matches:
        return [{
            "start": 0,
            "end": len(text),
            "speaker": "unresolved",
            "addressee": None,
            "attribution": "contextual",
            "marker": text[:min(4, len(text))],
            "text": text,
        }]

    turns = []
    for idx, match in enumerate(matches):
        start = match.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        while end > start and text[end - 1].isspace():
            end -= 1
        span_text = text[start:end]
        if not span_text:
            continue
        marker = match.group(0)
        # Require the entire name. 子 is also the first character of many disciples' names.
        alias = marker[:-1].removesuffix("問").removesuffix("對")
        if alias in alias_map:
            speaker = alias_map[alias]
            attribution = "explicit"
        else:
            speaker = "unresolved"
            attribution = "contextual"
        turns.append({
            "start": start,
            "end": end,
            "speaker": speaker,
            "addressee": None,
            "attribution": attribution,
            "marker": marker,
            "text": span_text,
        })
    return turns


def scaffold_corpus(books: set[int] | None = None, seed_path: Path = PILOT) -> dict:
    """Build a schema-valid annotations document covering selected books (or all 502 passages)."""
    people = {k: list(v) for k, v in BASE_PEOPLE.items()}
    seeded = {}
    if seed_path.exists():
        existing = json.loads(seed_path.read_bytes())
        for person_id, aliases in existing.get("people", {}).items():
            current = people.setdefault(person_id, [])
            for alias in aliases:
                if alias not in current:
                    current.append(alias)
        for row in existing.get("passages", []):
            seeded[row["passageId"]] = row

    alias_map = _alias_lookup(people)
    evidence = source_index()
    passages = []
    for book_file in sorted(BOOKS_DIR.glob("book-*.json")):
        book_data = json.loads(book_file.read_bytes())
        book_num = book_data["book"]["number"]
        if books is not None and book_num not in books:
            continue
        for item in book_data["passages"]:
            pid = item["id"]
            if pid in seeded:
                passages.append(seeded[pid])
                continue
            original = item["original"]["text"]
            passages.append({
                "passageId": pid,
                "originalSha256": hashlib.sha256(original.encode("utf-8")).hexdigest(),
                "reviewStatus": "draft",
                "themes": list(dict.fromkeys([evidence[pid]["theme"], *item.get("themes", [])])),
                "related": [],
                "turns": extract_draft_turns(original, alias_map),
                "note": evidence[pid].get("uncertain", "Draft segmentation. Check every turn before approval."),
            })
    return {
        "schemaVersion": 1,
        "origin": "ai-generated",
        "people": people,
        "passages": passages,
    }


def main():
    parser = argparse.ArgumentParser(description="Scaffold schema-valid draft annotations across the Analects.")
    parser.add_argument("--book", type=int, action="append", help="Limit scaffolding to specific book number(s).")
    parser.add_argument("--output", type=Path, required=True, help="Output JSON path (validated before write).")
    args = parser.parse_args()

    doc = scaffold_corpus(books=set(args.book) if args.book else None)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.output.with_suffix(args.output.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        validated = load_pilot(tmp)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(args.output)
    print(f"Scaffolded and validated {len(validated.passages)} passages -> {args.output}")


if __name__ == "__main__":
    main()
