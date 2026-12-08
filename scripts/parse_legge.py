"""Extract source units from the local Gutenberg #4094 TXT without aligning them."""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from corpus_models import BookNumber, CorpusModel, LineRange, PositiveNumber
from validate_corpus import PROJECT_ROOT


SOURCE_PATH = PROJECT_ROOT / "content" / "raw" / "analects" / "james-legge.txt"
BOOK_HEADING = re.compile(r"^BOOK\s+([IVXLC]+)\.\s+(.+)$")
CHINESE_BOOK_TITLE = re.compile(r"^[\u3400-\u9fff]+第[一二三四五六七八九十廿卅]+$")
ENGLISH_HEADING = re.compile(r"^(?:CHAPTER|CHAP\.?)\s+([IVXLC]+)\.?(?=\s|$)")
CHINESE_HEADING = re.compile(r"^【(第?[一二三四五六七八九十廿卅]+章)】")
HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
LATIN = re.compile(r"[A-Za-z]")
ROMAN_NUMBERS = {
    tens + ones: i * 10 + j
    for i, tens in enumerate(("", "X", "XX", "XXX", "XL", "L", "LX", "LXX", "LXXX", "XC"))
    for j, ones in enumerate(("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX"))
    if i or j
}
CHINESE_DIGITS = {label: number for number, label in enumerate("〇一二三四五六七八九")}
Language = Literal["zh-Hant", "en"]
ExcludedKind = Literal["front_matter", "back_matter", "book_title", "book_heading", "chapter_heading", "blank", "unclassified"]


class BookHeading(CorpusModel):
    number: BookNumber
    printed_label: str
    heading_line: PositiveNumber
    english_title: str
    chinese_title: str | None


class SourceUnit(CorpusModel):
    book_number: BookNumber
    language: Language
    printed_label: str
    occurrence: PositiveNumber
    heading_line: PositiveNumber
    text: str
    line_ranges: list[LineRange]


class Diagnostic(CorpusModel):
    code: str
    book_number: BookNumber
    line: PositiveNumber
    message: str


class ExcludedLines(CorpusModel):
    kind: ExcludedKind
    lines: LineRange


class Extraction(CorpusModel):
    snapshot_sha256: str
    line_count: PositiveNumber
    books: list[BookHeading]
    units: list[SourceUnit]
    excluded: list[ExcludedLines]
    diagnostics: list[Diagnostic]


@dataclass
class OpenUnit:
    printed_label: str
    occurrence: int
    heading_line: int
    fragments: list[str] = field(default_factory=list)
    line_ranges: list[LineRange] = field(default_factory=list)

    def append(self, line: int, text: str) -> None:
        self.fragments.append(text)
        add_line(self.line_ranges, line)


def add_line(ranges: list[LineRange], line: int) -> None:
    if ranges and ranges[-1].end == line - 1:
        ranges[-1].end = line
    else:
        ranges.append(LineRange(start=line, end=line))


def chapter_number(language: Language, label: str) -> int | None:
    """Interpret labels for diagnostics while retaining their printed spelling."""
    if language == "en":
        return ROMAN_NUMBERS.get(label)
    numeral = label.removeprefix("第").removesuffix("章")
    numeral = numeral.replace("廿", "二十").replace("卅", "三十")
    if "十" in numeral:
        tens, _, ones = numeral.partition("十")
        if (tens and tens not in CHINESE_DIGITS) or (ones and ones not in CHINESE_DIGITS):
            return None
        return 10 * CHINESE_DIGITS.get(tens, 1) + CHINESE_DIGITS.get(ones, 0)
    return int("".join(str(CHINESE_DIGITS[char]) for char in numeral))


def parse_legge(raw: bytes) -> Extraction:
    """Decode UTF-8 and extract independent Chinese and English streams."""
    lines = raw.decode("utf-8").splitlines()
    starts = [n for n, line in enumerate(lines, 1) if line.startswith("*** START OF THE PROJECT GUTENBERG EBOOK ")]
    ends = [n for n, line in enumerate(lines, 1) if line.startswith("*** END OF THE PROJECT GUTENBERG EBOOK ")]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        raise ValueError("expected one ordered Gutenberg START and END marker")
    start, end = starts[0], ends[0]
    book_heads = {
        n: match for n, line in enumerate(lines, 1)
        if start < n < end and (match := BOOK_HEADING.fullmatch(line.strip()))
    }
    if not book_heads:
        raise ValueError("no Roman-numbered book headings inside the Gutenberg body")

    titles = {
        n - 1: lines[n - 2].strip() for n in book_heads
        if n - 1 > start and CHINESE_BOOK_TITLE.fullmatch(lines[n - 2].strip())
    }
    body_start = min(min(book_heads), min(titles, default=end))
    result = Extraction(
        snapshotSha256=hashlib.sha256(raw).hexdigest(), lineCount=len(lines),
        books=[], units=[], excluded=[], diagnostics=[],
    )
    book: BookHeading | None = None
    open_units: dict[Language, OpenUnit] = {}
    occurrences: Counter[tuple[Language, str]] = Counter()
    previous_numbers: dict[Language, int] = {}
    unit_counts: Counter[Language] = Counter()

    def exclude(kind: ExcludedKind, line: int) -> None:
        if result.excluded and result.excluded[-1].kind == kind and result.excluded[-1].lines.end == line - 1:
            result.excluded[-1].lines.end = line
        else:
            result.excluded.append(ExcludedLines(kind=kind, lines=LineRange(start=line, end=line)))

    def report(code: str, line: int, message: str) -> None:
        assert book is not None
        result.diagnostics.append(Diagnostic(code=code, line=line, bookNumber=book.number, message=message))

    def close_unit(language: Language) -> None:
        unit = open_units.pop(language, None)
        if unit is None:
            return
        assert book is not None
        if not unit.fragments:
            report("empty_chapter", unit.heading_line, f"{language} {unit.printed_label} has no text.")
        result.units.append(SourceUnit(
            bookNumber=book.number, language=language, printedLabel=unit.printed_label,
            occurrence=unit.occurrence, headingLine=unit.heading_line,
            text="\n".join(unit.fragments), lineRanges=unit.line_ranges,
        ))

    def close_book() -> None:
        if book is None:
            return
        for language in tuple(open_units):
            close_unit(language)
        if unit_counts["en"] != unit_counts["zh-Hant"]:
            report(
                "language_count_mismatch", book.heading_line,
                f"Found {unit_counts['zh-Hant']} Chinese and {unit_counts['en']} English headings.",
            )
        occurrences.clear()
        previous_numbers.clear()
        unit_counts.clear()

    for n, raw_line in enumerate(lines, 1):
        line = raw_line.strip()
        if n < body_start or n >= end:
            exclude("front_matter" if n < body_start else "back_matter", n)
            continue
        if n in titles:
            exclude("book_title", n)
            continue
        if n in book_heads:
            close_book()
            label, english_title = book_heads[n].groups()
            number = ROMAN_NUMBERS.get(label)
            if number != len(result.books) + 1 or number > 20:
                raise ValueError(f"line {n}: unexpected book label {label}")
            book = BookHeading(
                number=number, printedLabel=label, headingLine=n,
                chineseTitle=titles.get(n - 1), englishTitle=english_title,
            )
            result.books.append(book)
            exclude("book_heading", n)
            continue
        if not line:
            exclude("blank", n)
            continue

        english = ENGLISH_HEADING.match(line)
        chinese = CHINESE_HEADING.match(line)
        heading = english or chinese
        language: Language = "zh-Hant" if chinese or (not english and HAN.search(line)) else "en"
        if heading:
            close_unit(language)
            label = heading[1]
            key = (language, label)
            occurrences[key] += 1
            number = chapter_number(language, label)
            expected = previous_numbers.get(language, 0) + 1
            if occurrences[key] > 1:
                report("duplicate_chapter_label", n, f"{language} repeats {label}; expected chapter {expected}.")
            elif number != expected:
                report("chapter_label_gap", n, f"{language} label {label} differs from expected chapter {expected}.")
            if number is not None:
                previous_numbers[language] = number
            unit_counts[language] += 1
            open_units[language] = OpenUnit(label, occurrences[key], n)
            line = line[heading.end():].strip()
            if not line:
                exclude("chapter_heading", n)
                continue

        unit = open_units.get(language)
        if unit is None or (not heading and (
            line.startswith(("CHAP", "BOOK")) or not (HAN.search(line) or LATIN.search(line))
        )):
            report("unclassified_line", n, "Inspect this line before assigning it to a source unit.")
            exclude("unclassified", n)
            continue
        if not heading and line.startswith("【一節】") and unit.fragments:
            report(
                "possible_missing_chapter_marker", n,
                "A new first section appears inside an existing Chinese unit.",
            )
        unit.append(n, line)

    close_book()
    result.units.sort(key=lambda unit: unit.heading_line)
    result.diagnostics.sort(key=lambda issue: (issue.line, issue.code))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=SOURCE_PATH, type=Path, help="path to the local Gutenberg TXT")
    parser.add_argument("--summary", action="store_true", help="omit source text and line classifications")
    args = parser.parse_args(argv)
    try:
        result = parse_legge(args.source.read_bytes())
    except (OSError, ValueError) as error:
        print(f"{args.source}: {error}", file=sys.stderr)
        return 1
    if args.summary:
        summary = result.model_dump(exclude={"units", "excluded"})
        summary["unitCounts"] = dict(Counter(unit.language for unit in result.units))
        print(json.dumps(summary, indent=2, ensure_ascii=True))
    else:
        print(result.model_dump_json(indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
