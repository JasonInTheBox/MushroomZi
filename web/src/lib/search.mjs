/** @typedef {{ passage_id: string, field: string, text: string, author: string, source_title: string, source_url: string, citation: string }} TextRecord */
/** @typedef {{ records: TextRecord[], idf: Map<string, number>, vectors: Map<string, number>[], englishPassageIds: Set<string> }} SearchIndex */
/** @typedef {{ passage_id: string, score: number, evidence: TextRecord, has_english_translation: boolean }} SearchResult */
/** @typedef {{ query: string, language: string, relevant_passage_ids: string[] }} EvaluationCase */
/** @typedef {{ query_count: number, hit_at_5: number, mrr: number, per_query: { query: string, language: string, first_relevant_rank: number | null }[] }} EvaluationSummary */

function normalize(text) {
    return text.normalize("NFKC").toLowerCase();
}

function isHan(character) {
    return /\p{Script=Han}/u.test(character);
}

/** Keep Latin words whole and add Chinese character unigrams and bigrams. @param {string} text */
export function tokenize(text) {
    const tokens = [];
    let run = "";
    let runKind = null;
    const flush = () => {
        if (!run) return;
        if (runKind === "han") {
            const characters = [...run];
            tokens.push(...characters);
            for (let index = 0; index < characters.length - 1; index += 1) {
                tokens.push(characters.slice(index, index + 2).join(""));
            }
        } else {
            tokens.push(run);
        }
        run = "";
    };

    for (const character of normalize(text)) {
        const kind = isHan(character)
            ? "han"
            : /[\p{L}\p{N}]/u.test(character)
                ? "word"
                : null;
        if (kind === null) {
            flush();
            runKind = null;
        } else {
            if (runKind !== kind) flush();
            runKind = kind;
            run += character;
        }
    }
    flush();
    return tokens;
}

/** Keep the first matching query token visible when a result is truncated. */
export function searchExcerpt(text, query) {
    const compact = text.replace(/\s+/g, " ").trim();
    const characters = Array.from(compact);
    const maxCharacters = 180;
    if (characters.length <= maxCharacters) return compact;

    const normalized = normalize(compact);
    const match = [...new Set(tokenize(query))]
        .map((token) => ({ token: normalize(token), index: normalized.indexOf(normalize(token)) }))
        .filter((candidate) => candidate.index >= 0)
        .sort((left, right) => left.index - right.index || right.token.length - left.token.length)[0];
    const matchPosition = match
        ? Array.from(normalized.slice(0, match.index)).length
        : 0;
    const start = Math.max(
        0,
        Math.min(matchPosition - Math.floor(maxCharacters / 2), characters.length - maxCharacters),
    );
    return `${start > 0 ? "…" : ""}${characters.slice(start, start + maxCharacters).join("")}${start + maxCharacters < characters.length ? "…" : ""}`;
}

function unitVector(counts, idf) {
    const weights = new Map();
    for (const [term, count] of counts) {
        if (idf.has(term)) weights.set(term, (1 + Math.log(count)) * idf.get(term));
    }
    const norm = Math.sqrt([...weights.values()].reduce((sum, weight) => sum + weight * weight, 0));
    if (!norm) return new Map();
    return new Map([...weights].map(([term, weight]) => [term, weight / norm]));
}

/** @param {TextRecord[]} records @returns {SearchIndex} */
export function buildSearchIndex(records) {
    const tokenCounts = records.map((record) => {
        const counts = new Map();
        for (const token of tokenize(record.text)) counts.set(token, (counts.get(token) ?? 0) + 1);
        return counts;
    });
    const documentFrequency = new Map();
    for (const counts of tokenCounts) {
        for (const term of counts.keys()) {
            documentFrequency.set(term, (documentFrequency.get(term) ?? 0) + 1);
        }
    }
    const idf = new Map(
        [...documentFrequency].map(([term, frequency]) => [
            term,
            Math.log((1 + records.length) / (1 + frequency)) + 1,
        ]),
    );
    return {
        records,
        idf,
        vectors: tokenCounts.map((counts) => unitVector(counts, idf)),
        englishPassageIds: new Set(
            records
                .filter((record) => record.field === "translation.en")
                .map((record) => record.passage_id),
        ),
    };
}

/** @param {SearchIndex} index @param {string} query @param {number} [limit] @returns {SearchResult[]} */
export function search(index, query, limit = 5) {
    if (!Number.isInteger(limit) || limit < 1) throw new RangeError("limit must be a positive integer");
    const queryCounts = new Map();
    for (const token of tokenize(query)) queryCounts.set(token, (queryCounts.get(token) ?? 0) + 1);
    const queryVector = unitVector(queryCounts, index.idf);
    if (!queryVector.size) return [];

    const bestByPassage = new Map();
    index.records.forEach((record, recordIndex) => {
        let score = 0;
        for (const [term, queryWeight] of queryVector) {
            score += queryWeight * (index.vectors[recordIndex].get(term) ?? 0);
        }
        const current = bestByPassage.get(record.passage_id);
        if (score > 0 && (!current || score > current.score)) {
            bestByPassage.set(record.passage_id, {
                passage_id: record.passage_id,
                score,
                evidence: record,
                has_english_translation: index.englishPassageIds.has(record.passage_id),
            });
        }
    });
    return [...bestByPassage.values()]
        .sort((left, right) =>
            right.score - left.score ||
            (left.passage_id < right.passage_id ? -1 : left.passage_id > right.passage_id ? 1 : 0),
        )
        .slice(0, limit);
}

/** @param {SearchIndex} index @param {EvaluationCase[]} cases @returns {EvaluationSummary} */
export function evaluateSearch(index, cases) {
    const per_query = cases.map((item) => {
        const relevant = new Set(item.relevant_passage_ids);
        const results = search(index, item.query, Math.max(1, index.records.length));
        const rank = results.findIndex((result) => relevant.has(result.passage_id));
        return {
            query: item.query,
            language: item.language,
            first_relevant_rank: rank < 0 ? null : rank + 1,
        };
    });
    const query_count = per_query.length;
    const hits = per_query.filter(
        (item) => item.first_relevant_rank !== null && item.first_relevant_rank <= 5,
    ).length;
    const reciprocalRanks = per_query
        .filter((item) => item.first_relevant_rank !== null)
        .map((item) => 1 / item.first_relevant_rank);
    return {
        query_count,
        hit_at_5: query_count ? hits / query_count : 0,
        mrr: query_count ? reciprocalRanks.reduce((sum, rank) => sum + rank, 0) / query_count : 0,
        per_query,
    };
}

/** Fetch the generated, text-only search asset after the user starts a search. @returns {Promise<TextRecord[]>} */
export async function loadSearchRecords() {
    const response = await fetch("/search-index.json");
    if (!response.ok) throw new Error(`Search index request failed (${response.status})`);
    const payload = await response.json();
    if (payload?.version !== 1 || !Array.isArray(payload.records)) {
        throw new Error("Search index has an unsupported format");
    }
    return payload.records;
}
