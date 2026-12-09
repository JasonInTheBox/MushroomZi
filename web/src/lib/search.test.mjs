import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const rankerPath = fileURLToPath(new URL("./search.mjs", import.meta.url));
const ranker = existsSync(rankerPath) ? await import("./search.mjs") : {};
const virtualenvPythonPath = path.join(
    repoRoot,
    ".venv",
    process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
);
const pythonPath = process.env.PYTHON || (existsSync(virtualenvPythonPath) ? virtualenvPythonPath : "python");
const tempDirectory = mkdtempSync(path.join(tmpdir(), "mushroomzi-search-"));
const recordsPath = path.join(tempDirectory, "search-records.json");
execFileSync(
    pythonPath,
    [path.join(repoRoot, "scripts/search_analects.py"), "--export-records", recordsPath],
    { cwd: repoRoot, encoding: "utf8" },
);
const records = JSON.parse(readFileSync(recordsPath, "utf8")).records;
const cases = JSON.parse(
    readFileSync(path.join(repoRoot, "scripts/fixtures/search-evaluation.json"), "utf8"),
);
rmSync(tempDirectory, { recursive: true, force: true });

function requiredFunction(name) {
    assert.equal(typeof ranker[name], "function", `search module must export ${name}`);
    return ranker[name];
}

test("tokenizes English words with NFKC and case folding", () => {
    assert.deepEqual(requiredFunction("tokenize")("ＬＥＡＲＮ Practice"), ["learn", "practice"]);
});

test("centers long result excerpts on matching query text", () => {
    const searchExcerpt = requiredFunction("searchExcerpt");
    const text = `${"opening context ".repeat(30)}shengren${" closing context".repeat(30)}`;
    const excerpt = searchExcerpt(text, "shengren");
    assert.match(excerpt, /shengren/);
    assert.match(excerpt, /^…/);
    assert.match(excerpt, /…$/);
});

test("exports Legge and the retained Muller translation with distinct attribution", () => {
    const translations = records.filter((record) => record.field === "translation.en");
    assert.equal(translations.filter((record) => record.author === "James Legge").length, 488);
    assert.deepEqual(
        translations.filter((record) => record.author === "A. Charles Muller").map((record) => record.passage_id),
        ["analects.14.37"],
    );
    const translation = translations.find((record) => record.passage_id === "analects.14.28");
    assert.equal(translation.source_title, "The Chinese Classics — Volume 1: Confucian Analects");
    assert.equal(translation.source_url, "https://www.gutenberg.org/ebooks/4094.txt.utf-8");
    assert.match(translation.citation, /Book XIV, Chapter XXX\b/);
});

test("indexes Chinese unigrams and bigrams, including one-character queries", () => {
    const { buildSearchIndex, search, tokenize } = ranker;
    requiredFunction("buildSearchIndex");
    requiredFunction("search");
    assert.deepEqual(tokenize("學而"), ["學", "而", "學而"]);
    const index = buildSearchIndex([
        { passage_id: "analects.01.01", field: "classical_chinese_original", text: "學而", author: "The Analects", citation: "1.1" },
    ]);
    assert.equal(search(index, "學")[0].passage_id, "analects.01.01");
});

test("requires pinyin tone marks", () => {
    const { buildSearchIndex, search } = ranker;
    requiredFunction("buildSearchIndex");
    requiredFunction("search");
    const index = buildSearchIndex([
        { passage_id: "analects.01.01", field: "original_variant.pinyin", text: "xué ér", author: "The Analects", citation: "1.1" },
    ]);
    assert.deepEqual(search(index, "xue"), []);
    assert.equal(search(index, "xué")[0].passage_id, "analects.01.01");
});

test("searches English text and records whether the passage has an English translation", () => {
    const { buildSearchIndex, search } = ranker;
    requiredFunction("buildSearchIndex");
    requiredFunction("search");
    const index = buildSearchIndex([
        { passage_id: "analects.01.01", field: "translation.en", text: "Learn and practice", author: "A. Charles Muller", citation: "1.1" },
        { passage_id: "analects.01.02", field: "classical_chinese_original", text: "有朋", author: "The Analects", citation: "1.2" },
    ]);
    const result = search(index, "practice")[0];
    assert.equal(result.passage_id, "analects.01.01");
    assert.equal(result.has_english_translation, true);
    assert.equal(search(index, "有朋")[0].has_english_translation, false);
});

test("returns no results for empty and non-matching queries", () => {
    const { buildSearchIndex, search } = ranker;
    requiredFunction("buildSearchIndex");
    requiredFunction("search");
    const index = buildSearchIndex([
        { passage_id: "analects.01.01", field: "translation.en", text: "Learn and practice", author: "A. Charles Muller", citation: "1.1" },
    ]);
    assert.deepEqual(search(index, "   "), []);
    assert.deepEqual(search(index, "unrelatedword"), []);
});

test("orders equal scores by passage ID", () => {
    const { buildSearchIndex, search } = ranker;
    requiredFunction("buildSearchIndex");
    requiredFunction("search");
    const index = buildSearchIndex([
        { passage_id: "analects.01.02", field: "translation.en", text: "learning", author: "Translator", citation: "1.2" },
        { passage_id: "analects.01.01", field: "translation.en", text: "learning", author: "Translator", citation: "1.1" },
    ]);
    assert.deepEqual(search(index, "learning").map((result) => result.passage_id), [
        "analects.01.01",
        "analects.01.02",
    ]);
});

test("deduplicates a passage and keeps its highest-scoring evidence", () => {
    const { buildSearchIndex, search } = ranker;
    requiredFunction("buildSearchIndex");
    requiredFunction("search");
    const index = buildSearchIndex([
        { passage_id: "analects.01.01", field: "translation.en", text: "practice", author: "Translator", citation: "1.1" },
        { passage_id: "analects.01.01", field: "scholarly_interpretation.en", text: "practice learning learning", author: "A. Charles Muller", citation: "1.1, note 1" },
    ]);
    const results = search(index, "practice learning");
    assert.equal(results.length, 1);
    assert.equal(results[0].evidence.field, "scholarly_interpretation.en");
    assert.equal(results[0].evidence.citation, "1.1, note 1");
});

test("rejects non-success search index responses", async () => {
    const loadSearchRecords = requiredFunction("loadSearchRecords");
    const originalFetch = globalThis.fetch;
    globalThis.fetch = async () => ({ ok: false, status: 503 });
    try {
        await assert.rejects(loadSearchRecords(), /503/);
    } finally {
        globalThis.fetch = originalFetch;
    }
});

test("matches the reviewed Python evaluation ranks and metrics", () => {
    const { buildSearchIndex, evaluateSearch } = ranker;
    requiredFunction("buildSearchIndex");
    requiredFunction("evaluateSearch");
    const summary = evaluateSearch(buildSearchIndex(records), cases);
    assert.deepEqual(
        summary.per_query.map((item) => item.first_relevant_rank),
        cases.map(() => 1),
    );
    const pythonSummary = JSON.parse(execFileSync(
        pythonPath,
        [path.join(repoRoot, "scripts/search_analects.py"), "--evaluate"],
        { cwd: repoRoot, encoding: "utf8" },
    ));
    assert.deepEqual(summary, pythonSummary);
});
