"""Generate a validated preview of reviewed Legge translations outside content/."""
import argparse
import hashlib
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

from pydantic import Field

from align_legge import SECTION_MARKER, build_alignment, load_alignment_books
from corpus_models import BookRecord, CorpusModel, LineRange, NonBlank, PositiveNumber, SourceEdition, SourceRef, Translation
from parse_legge import SOURCE_PATH, Extraction, Language, SourceUnit, add_line, parse_legge
from validate_corpus import PROJECT_ROOT, book_errors, build_book_validator, load_json


REVIEW_PATH = PROJECT_ROOT / "content" / "legge-reviewed-mappings.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "artifacts" / "legge-stage"
NUMBERED_PARAGRAPH = re.compile(r"\n(?=[0-9]+\.\s)")
HYPHENATED_WRAP = re.compile(r"(?<!-)-\n(?=[A-Za-z])")
Headings = Annotated[list[PositiveNumber], Field(min_length=1)]


class ReviewedSlice(CorpusModel):
    heading_line: PositiveNumber
    start: Annotated[int, Field(ge=0)]
    end: PositiveNumber


class ReviewedMapping(CorpusModel):
    passage_id: Annotated[str, Field(pattern=r"^analects\.[0-9]{2}\.[0-9]{2}$")]
    insert_after: PositiveNumber | None = None
    replace_original: bool = False
    chinese_headings: Headings
    english_headings: Headings
    chinese_slices: list[ReviewedSlice] = Field(default_factory=list)
    english_slices: list[ReviewedSlice] = Field(default_factory=list)
    reason: NonBlank


class UnresolvedPassage(CorpusModel):
    passage_id: NonBlank
    reason: NonBlank


class ReviewedMappings(CorpusModel):
    schema_version: Literal[1]
    source: SourceEdition
    corpus_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    mappings: Annotated[list[ReviewedMapping], Field(min_length=1)]
    unresolved: list[UnresolvedPassage] = Field(default_factory=list)


@dataclass(frozen=True)
class ReviewedExcerpt:
    unit: SourceUnit
    selection: ReviewedSlice | None

    @property
    def text(self) -> str:
        return self.unit.text if self.selection is None else self.unit.text[self.selection.start:self.selection.end].strip()

    def raw_line_ranges(self) -> list[LineRange]:
        if self.selection is None:
            return self.unit.line_ranges
        text = self.unit.text[self.selection.start:self.selection.end]
        start = self.selection.start + len(text) - len(text.lstrip())
        end = start + len(text.strip())
        first = self.unit.text.count("\n", 0, start)
        last = self.unit.text.count("\n", 0, end - 1)
        raw_lines = [line for span in self.unit.line_ranges for line in range(span.start, span.end + 1)]
        ranges = []
        for line in raw_lines[first:last + 1]:
            add_line(ranges, line)
        return ranges


def reviewed_units(
    decision: ReviewedMapping, units: dict[int, SourceUnit], used: dict[int, list[tuple[int, int]]],
    book: int, language: Language,
) -> list[ReviewedExcerpt]:
    passage_id = decision.passage_id
    headings = decision.english_headings if language == "en" else decision.chinese_headings
    slices = decision.english_slices if language == "en" else decision.chinese_slices
    by_heading = {selection.heading_line: selection for selection in slices}
    if headings != sorted(set(headings)):
        raise ValueError(f"{passage_id}: source headings must be unique and in ascending order")
    if len(by_heading) != len(slices) or by_heading.keys() - set(headings):
        raise ValueError(f"{passage_id}: slices must name distinct selected source headings")
    result = []
    for heading in headings:
        unit = units.get(heading)
        if unit is None or unit.book_number != book or unit.language != language or not unit.line_ranges:
            label = "English" if language == "en" else "Chinese"
            raise ValueError(f"{passage_id}: invalid {label} heading {heading} for book {book}")
        selection = by_heading.get(heading)
        start, end = (selection.start, selection.end) if selection else (0, len(unit.text))
        if not (0 <= start < end <= len(unit.text)) or not unit.text[start:end].strip():
            raise ValueError(f"{passage_id}: invalid character offsets at heading {heading}")
        if any(start < occupied_end and occupied_start < end for occupied_start, occupied_end in used[heading]):
            raise ValueError(f"{passage_id}: cannot reuse source heading {heading} at overlapping character offsets")
        used[heading].append((start, end))
        result.append(ReviewedExcerpt(unit, selection))
    return result


def source_ref(source: SourceEdition, book_label: str, excerpt: ReviewedExcerpt) -> dict:
    unit = excerpt.unit
    reference = SourceRef(
        sourceId=source.id,
        locator=f"Book {book_label}, Chapter {unit.printed_label} (occurrence {unit.occurrence})",
        lineRanges=excerpt.raw_line_ranges(),
    ).model_dump()
    if excerpt.selection is not None:
        reference["characterOffsets"] = {
            "start": excerpt.selection.start, "end": excerpt.selection.end,
        }
    return reference


def unassigned_ranges(
    extraction: Extraction, source: SourceEdition, used: dict[int, list[tuple[int, int]]],
    book_labels: dict[int, str], language: Language,
) -> list[dict]:
    result = []
    for unit in extraction.units:
        if unit.language != language:
            continue
        cursor = 0
        occupied = sorted(used.get(unit.heading_line, []))
        for start, end in [*occupied, (len(unit.text), len(unit.text))]:
            if unit.text[cursor:start].strip():
                selection = ReviewedSlice(headingLine=unit.heading_line, start=cursor, end=start) if occupied else None
                result.append({
                    "bookNumber": unit.book_number,
                    "headingLine": unit.heading_line,
                    **source_ref(source, book_labels[unit.book_number], ReviewedExcerpt(unit, selection)),
                })
            cursor = end
    return result


def stage_corpus(extraction: Extraction, books: list[BookRecord], review: ReviewedMappings) -> dict[str, bytes]:
    source = review.source
    if source.snapshot_sha256 != extraction.snapshot_sha256:
        raise ValueError("reviewed source digest does not match the current TXT")
    alignment = build_alignment(extraction, books)
    if review.corpus_sha256 != alignment["corpusSha256"]:
        raise ValueError("reviewed corpus digest does not match the current books")

    staged_books = [book.model_dump(exclude_unset=True) for book in sorted(books, key=lambda book: book.book.number)]
    passages = {
        passage["id"]: (book["book"]["number"], passage)
        for book in staged_books for passage in book["passages"]
    }
    book_labels = {book.number: book.printed_label for book in extraction.books}
    units = {unit.heading_line: unit for unit in extraction.units}
    used, reviewed = defaultdict(list), set()
    mappings = []
    for decision in sorted(review.mappings, key=lambda decision: decision.passage_id):
        passage_id = decision.passage_id
        if decision.insert_after is not None:
            _, book, number = passage_id.split(".")
            anchor = passages.get(f"analects.{book}.{decision.insert_after:02}")
            if not anchor or passage_id in passages or decision.replace_original:
                raise ValueError(f"{passage_id}: invalid insertion")
            rows = staged_books[anchor[0] - 1]["passages"]
            row = {"id": passage_id, "number": int(number), "translations": [], "commentary": [], "themes": []}
            rows.insert(rows.index(anchor[1]) + 1, row)
            passages[passage_id] = (anchor[0], row)
        if passage_id in reviewed or passage_id not in passages:
            raise ValueError(f"unknown or duplicate reviewed passage ID: {passage_id}")
        reviewed.add(passage_id)
        book, passage = passages[passage_id]
        chinese = reviewed_units(decision, units, used, book, "zh-Hant")
        english = reviewed_units(decision, units, used, book, "en")
        english_refs = [source_ref(source, book_labels[book], unit) for unit in english]
        if decision.insert_after is not None or decision.replace_original:
            passage["original"] = {
                "language": "zh", "script": "Hant", "textType": "classical_chinese",
                "text": "".join(SECTION_MARKER.sub("", part.text).replace("\n", "") for part in chinese),
                "source": {
                    "title": source.title, "url": source.url, "edition": source.edition,
                    "citation": " / ".join(source_ref(source, book_labels[book], part)["locator"] for part in chinese),
                },
            }
        translation = Translation(
            id=f"{passage_id}.en.{source.id.removeprefix('analects-')}", language="en",
            text="\n\n".join(
                " ".join(HYPHENATED_WRAP.sub("-", paragraph).splitlines())
                for unit in english for paragraph in NUMBERED_PARAGRAPH.split(unit.text)
            ),
            translator="James Legge",
            source={
                "title": source.title, "url": source.url, "edition": source.edition,
                "citation": " / ".join(ref["locator"] for ref in english_refs),
            },
            rights={"reuseStatus": source.rights.status, "notes": source.rights.basis},
        )
        passage["translations"] = [
            translation.model_dump(exclude_unset=True),
            *(item for item in passage["translations"] if item["id"] != f"{passage_id}.en.muller"),
        ]
        mappings.append({
            "passageId": passage_id, "translationId": translation.id, "reason": decision.reason,
            "chineseHeadings": decision.chinese_headings, "englishHeadings": decision.english_headings,
            "chinese": [source_ref(source, book_labels[book], unit) for unit in chinese],
            "english": english_refs,
        })

    unresolved = {entry.passage_id for entry in review.unresolved}
    if len(unresolved) != len(review.unresolved) or unresolved & reviewed or unresolved - passages.keys():
        raise ValueError("unresolved passages must be distinct, canonical, and unstaged")
    validator, seen_ids = build_book_validator(), {}
    files = {}
    for book in staged_books:
        path = Path(f"book-{book['book']['number']:02}.json")
        errors = book_errors(book, path, validator, seen_ids)
        if errors:
            raise ValueError("invalid staged book:\n" + "\n".join(errors))
        files[path.name] = json_bytes(book)

    pending = defaultdict(list)
    for row in alignment["passages"]:
        if row["passageId"] not in reviewed and row["passageId"] not in unresolved:
            pending[row["status"], row["reason"]].append(row["passageId"])
    files["manifest.json"] = json_bytes({
        "schemaVersion": 1,
        "source": source.model_dump(exclude_unset=True),
        "corpusSha256": review.corpus_sha256,
        "reviewedCount": len(reviewed),
        "mappings": mappings,
        "unresolved": [entry.model_dump() for entry in sorted(review.unresolved, key=lambda entry: entry.passage_id)],
        "unassignedEnglish": unassigned_ranges(extraction, source, used, book_labels, "en"),
        "unassignedChinese": unassigned_ranges(extraction, source, used, book_labels, "zh-Hant"),
        "pendingGroups": [
            {"status": status, "reason": reason, "passageIds": ids}
            for (status, reason), ids in sorted(pending.items())
        ],
        "bookChecksums": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
    })
    return files


def json_bytes(value: dict) -> bytes:
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def write_stage(output: Path, files: dict[str, bytes]) -> bool:
    output = output.resolve()
    if output.is_relative_to((PROJECT_ROOT / "content").resolve()):
        raise ValueError("staging output must be outside content/")
    if output.exists():
        if output.is_dir() and {path.name for path in output.iterdir()} == files.keys() and all(
            (output / name).is_file() and (output / name).read_bytes() == data for name, data in files.items()
        ):
            return False
        raise ValueError(f"{output} already exists with different contents. Choose a new staging directory.")

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp) / "corpus"
        staged.mkdir()
        for name, data in files.items():
            (staged / name).write_bytes(data)
        staged.rename(output)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="new staging directory")
    args = parser.parse_args()
    try:
        review = ReviewedMappings.model_validate(load_json(REVIEW_PATH))
        books = load_alignment_books()
        files = stage_corpus(parse_legge(SOURCE_PATH.read_bytes()), books, review)
        wrote = write_stage(args.output, files)
    except (OSError, ValueError) as error:
        print(f"Legge staging stopped: {error}", file=sys.stderr)
        return 1
    action = "Wrote" if wrote else "Verified identical"
    print(f"{action} {len(books)} staged books with {len(review.mappings)} reviewed translations in {args.output.resolve()}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
