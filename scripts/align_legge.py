"""Propose source-to-passage mappings without writing corpus files."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher

from corpus_models import BookRecord
from parse_legge import HAN, SOURCE_PATH, Extraction, SourceUnit, chapter_number, parse_legge
from validate_corpus import PROJECT_ROOT


SECTION_MARKER = re.compile(r"【\s*第?[一二三四五六七八九十廿卅]+\s*節\s*】")
COMPARISON_VARIANTS = str.maketrans({"爲": "為", "説": "說", "衞": "衛"})
MULLER_BASELINE = "758cc67e7d218d99ea4ca955491125eb9007d525"


def load_alignment_books() -> list[BookRecord]:
    """Read the historical records pinned by the reviewed alignment."""
    books = []
    for number in range(1, 21):
        path = f"content/books/book-{number:02}.json"
        try:
            raw = subprocess.check_output(
                ["git", "show", f"{MULLER_BASELINE}:{path}"], cwd=PROJECT_ROOT, stderr=subprocess.PIPE
            )
        except subprocess.CalledProcessError as error:
            raise ValueError(f"Git history must include the migration baseline {MULLER_BASELINE[:7]}") from error
        books.append(BookRecord.model_validate_json(raw))
    return books


def comparison_text(text: str) -> str:
    text = SECTION_MARKER.sub("", text)
    return "".join(HAN.findall(unicodedata.normalize("NFKC", text).translate(COMPARISON_VARIANTS)))


def exact_windows(chinese: list[str], longest: int) -> dict[str, list[range]]:
    """Index adjacent Chinese units together to expose differences in boundaries."""
    windows = defaultdict(list)
    for start in range(len(chinese)):
        joined = ""
        for end in range(start, len(chinese)):
            if not chinese[end] or len(joined) + len(chinese[end]) > longest:
                break
            joined += chinese[end]
            windows[joined].append(range(start, end + 1))
    return windows


def review_suggestions(
    original: str, chinese: list[str], region: range, *, include_partial: bool = False,
) -> list[tuple[str, range, float]]:
    suggestions = []
    for index in region:
        text = chinese[index]
        if not original or not text:
            continue
        comparison = SequenceMatcher(None, original, text, autojunk=False)
        score = comparison.ratio()
        contained = original in text or text in original
        if contained or score >= 0.60:
            suggestions.append(("contained" if contained else "similar", range(index, index + 1), score))
        elif include_partial and len(original) >= 12 and score >= 0.40:
            matched = sum(block.size for block in comparison.get_matching_blocks())
            if matched / len(original) >= 0.90:
                suggestions.append(("partial_overlap", range(index, index + 1), score))
    suggestions.sort(key=lambda item: (item[0] != "contained", -item[2], item[1].start))
    return suggestions[:3]


def chapter_units_by_number(units: list[SourceUnit]) -> dict[int, list[SourceUnit]]:
    by_number = defaultdict(list)
    for unit in units:
        number = chapter_number(unit.language, unit.printed_label)
        if number is not None:
            by_number[number].append(unit)
    return by_number


def align_book(book: BookRecord, units: list[SourceUnit], flagged_headings: set[int]) -> list[dict]:
    chinese = [unit for unit in units if unit.language == "zh-Hant"]
    english = [unit for unit in units if unit.language == "en"]
    chinese_numbers = chapter_units_by_number(chinese)
    english_numbers = chapter_units_by_number(english)
    ordered_passages = sorted(book.passages, key=lambda passage: passage.number)
    originals = [comparison_text(passage.original.text) for passage in ordered_passages]
    source_texts = [comparison_text(unit.text) for unit in chinese]
    windows = exact_windows(source_texts, max(map(len, originals)))
    exact = [windows.get(original, []) for original in originals]
    original_counts = Counter(originals)
    owners = Counter(position for matches in exact for window in matches for position in window)

    unique = {
        i: matches[0].start for i, matches in enumerate(exact)
        if len(matches) == 1 and len(matches[0]) == 1 and owners[matches[0].start] == 1
    }
    anchors = {
        i: position for i, position in unique.items()
        if all((i - other) * (position - other_position) > 0
               for other, other_position in unique.items() if other != i)
    }

    rows = []
    crossed_anchors = set()
    for index, (passage, original, matches) in enumerate(zip(ordered_passages, originals, exact, strict=True)):
        reasons, candidates = [], []
        if matches:
            proposed = [("exact" if len(window) == 1 else "adjacent_exact", window, 1.0) for window in matches]
            if original_counts[original] > 1:
                reasons.append("Repeated canonical text")
            if len(matches) > 1:
                reasons.append("Multiple exact Chinese matches")
            elif len(matches[0]) > 1:
                reasons.append("One canonical passage spans adjacent Legge units")
            elif index not in anchors:
                reasons.append("Exact evidence overlaps another candidate or conflicts with passage order")
        else:
            # Include bounding anchors so a nearby text that spans this passage stays visible.
            lo = max((pos for i, pos in anchors.items() if i < index), default=0)
            hi = min((pos for i, pos in anchors.items() if i > index), default=len(chinese) - 1)
            region = range(lo, hi + 1)
            proposed = review_suggestions(original, source_texts, region)
            if proposed:
                reasons.append("Text or boundary needs review")
            else:
                proposed = review_suggestions(
                    original, source_texts, range(len(chinese)), include_partial=True
                )
                reasons.append("Book-wide fallback needs review" if proposed else "No candidate found in this book")
                for _, window, score in proposed:
                    if window.start not in region and score >= 0.95:
                        crossed_anchors.update(
                            i for i, position in anchors.items()
                            if (index - i) * (window.start - position) < 0
                        )

        for method, window, score in proposed:
            source_group = [chinese[position] for position in window]
            translations = []
            if method in ("exact", "adjacent_exact"):
                for unit in source_group:
                    number = chapter_number(unit.language, unit.printed_label)
                    others = english_numbers.get(number, [])
                    if len(chinese_numbers.get(number, [])) == len(others) == 1:
                        translations.extend(others)
                    else:
                        reasons.append("Printed label does not identify one unit in both languages")
                if any(unit.heading_line in flagged_headings for unit in source_group + translations):
                    reasons.append("Source parser flagged a candidate unit")
            candidates.append({
                "method": method, "score": round(score, 3),
                "chineseHeadings": [unit.heading_line for unit in source_group],
                "englishHeadings": [unit.heading_line for unit in translations],
            })

        rows.append({
            "passageId": passage.id,
            "bookNumber": book.book.number,
            "existingTranslationCount": len(passage.translations),
            "chineseExcerpt": " ".join(passage.original.text.split())[:50],
            "status": ("review" if reasons else "direct_candidate") if candidates else "unresolved",
            "reason": ". ".join(dict.fromkeys(reasons)) or "Unique exact Chinese match in order with a unique bilingual label",
            "candidates": candidates,
        })
    for index in sorted(crossed_anchors):
        row = rows[index]
        reason = "Possible change in passage order near a strong book-wide suggestion"
        if row["status"] == "review":
            reason = f"{row['reason']}. {reason}"
        row["status"] = "review"
        row["reason"] = reason
    return rows


def build_alignment(extraction: Extraction, books: list[BookRecord]) -> dict:
    books = sorted(books, key=lambda book: book.book.number)
    if [book.book.number for book in books] != [book.number for book in extraction.books]:
        raise ValueError("canonical books and source books must have the same book numbers")
    ids = [passage.id for book in books for passage in book.passages]
    if len(ids) != len(set(ids)):
        raise ValueError("canonical passage IDs must be unique")

    by_book = defaultdict(list)
    flagged = set()
    heading_issues = {"duplicate_chapter_label", "chapter_label_gap", "empty_chapter"}
    for issue in extraction.diagnostics:
        if issue.code in heading_issues:
            flagged.add(issue.line)
    uncertain = {issue.line for issue in extraction.diagnostics if issue.code == "possible_missing_chapter_marker"}
    for unit in extraction.units:
        by_book[unit.book_number].append(unit)
        if any(span.start <= line <= span.end for span in unit.line_ranges for line in uncertain):
            flagged.add(unit.heading_line)

    passages = [row for book in books for row in align_book(book, by_book[book.book.number], flagged)]
    uses = defaultdict(list)
    for row in passages:
        for candidate in row["candidates"]:
            for line in candidate["chineseHeadings"] + candidate["englishHeadings"]:
                uses[line].append((row["passageId"], row["status"]))
    source_units = []
    for unit in extraction.units:
        assigned = uses[unit.heading_line]
        passage_ids = sorted({passage_id for passage_id, _ in assigned})
        status = "unassigned"
        if assigned:
            status = "direct_candidate" if len(assigned) == 1 and assigned[0][1] == "direct_candidate" else "review"
        source_units.append({
            **unit.model_dump(exclude={"text"}), "status": status, "passageIds": passage_ids,
        })

    corpus = json.dumps(
        [book.model_dump(exclude_unset=True) for book in books],
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    passage_counts = Counter(row["status"] for row in passages)
    source_counts = Counter(unit["status"] for unit in source_units)
    return {
        "snapshotSha256": extraction.snapshot_sha256,
        "corpusSha256": hashlib.sha256(corpus).hexdigest(),
        "passageCounts": {status: passage_counts[status] for status in ("direct_candidate", "review", "unresolved")},
        "sourceUnitCounts": {status: source_counts[status] for status in ("direct_candidate", "review", "unassigned")},
        "passages": passages,
        "sourceUnits": source_units,
    }


def format_locator(unit: dict) -> str:
    ranges = ", ".join(
        str(span["start"]) if span["start"] == span["end"] else f"{span['start']}–{span['end']}"
        for span in unit["lineRanges"]
    )
    return f"{unit['printedLabel']} #{unit['occurrence']} (heading {unit['headingLine']}, text {ranges or 'none'})"


def render_markdown(report: dict) -> str:
    lines = [
        "# Legge alignment review",
        "",
        "Read-only proposals for review. A direct candidate has exact normalized Chinese evidence and a unique",
        "printed label in both language streams. Other rows require review. A source unit listed as unassigned",
        "has no proposal in this report. It can still cover a canonical passage.",
        "",
        "Read the cited lines in `content/raw/analects/james-legge.txt` before approving a mapping.",
        "The # after a printed label is its occurrence in that book and language. A similarity score",
        "measures character overlap in sequence and does not express confidence in a translation.",
        "The JSON report also links every source unit back to the passage proposals that cite it.",
        "",
        f"- Source SHA-256: `{report['snapshotSha256']}`",
        f"- Canonical input SHA-256: `{report['corpusSha256']}`",
        f"- Canonical passages: {', '.join(f'{count} {status}' for status, count in report['passageCounts'].items())}",
        f"- Source units: {', '.join(f'{count} {status}' for status, count in report['sourceUnitCounts'].items())}",
    ]
    units = {unit["headingLine"]: unit for unit in report["sourceUnits"]}
    book_number = None
    for row in report["passages"]:
        if row["bookNumber"] != book_number:
            book_number = row["bookNumber"]
            lines += [
                "", f"## Book {book_number}", "",
                "| Passage | Status | Chinese evidence | English candidates | Reason |",
                "|---|---|---|---|---|",
            ]
        zh, en = [], []
        for candidate in row["candidates"]:
            evidence = " + ".join(format_locator(units[line]) for line in candidate["chineseHeadings"])
            zh.append(f"{candidate['method']} {candidate['score']:.3f}: {evidence}")
            en.append(" + ".join(format_locator(units[line]) for line in candidate["englishHeadings"]) or "—")
        excerpt = row["chineseExcerpt"].replace("|", "\\|")
        lines.append(
            f"| `{row['passageId']}` {excerpt} | {row['status']} | {'<br>'.join(zh)} | "
            f"{'<br>'.join(en)} | {row['reason']} |"
        )

    lines += ["", "## Source units without a proposal", "", "| Book | Language | Raw location |", "|---|---|---|"]
    for unit in report["sourceUnits"]:
        if unit["status"] == "unassigned":
            lines.append(f"| {unit['bookNumber']} | {unit['language']} | {format_locator(unit)} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args()
    try:
        report = build_alignment(parse_legge(SOURCE_PATH.read_bytes()), load_alignment_books())
    except (OSError, ValueError) as error:
        print(f"Alignment stopped: {error}", file=sys.stderr)
        return 1
    sys.stdout.reconfigure(encoding="utf-8")
    if args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        sys.stdout.write(render_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
