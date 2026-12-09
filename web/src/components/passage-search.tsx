"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { buildSearchIndex, loadSearchRecords, search, searchExcerpt } from "@/lib/search.mjs";

type SearchStatus = "idle" | "loading" | "ready" | "error";

function evidenceLabel(field: string) {
    if (field === "classical_chinese_original") return "Original text · 原文";
    if (field === "original_variant.simplified") return "Simplified variant · 簡體字";
    if (field === "original_variant.pinyin") return "Pinyin · 拼音";
    if (field.startsWith("translation.")) return "Translation · 翻譯";
    if (field.startsWith("scholarly_interpretation.")) return "Scholarly note · 學術註釋";
    return "Text · 文字";
}

function evidenceLanguage(field: string) {
    if (field.endsWith(".en")) return "en";
    if (field.endsWith(".pinyin")) return "zh-Latn-pinyin";
    if (field.endsWith(".simplified") || field.endsWith(".zh-Hans")) return "zh-Hans";
    return "zh-Hant";
}

export default function PassageSearch() {
    const [query, setQuery] = useState("");
    const [status, setStatus] = useState<SearchStatus>("idle");
    const [results, setResults] = useState<ReturnType<typeof search>>([]);
    const [retryVersion, setRetryVersion] = useState(0);
    const searchInputRef = useRef<HTMLInputElement>(null);
    const indexPromise = useRef<Promise<ReturnType<typeof buildSearchIndex>> | null>(null);

    function updateQuery(value: string) {
        setQuery(value);
        setResults([]);
        setStatus(value.trim() ? "loading" : "idle");
    }

    function retrySearch() {
        searchInputRef.current?.focus();
        setResults([]);
        setStatus("loading");
        setRetryVersion((version) => version + 1);
    }

    useEffect(() => {
        let active = true;
        if (!query.trim()) {
            return () => { active = false; };
        }

        if (!indexPromise.current) {
            indexPromise.current = loadSearchRecords()
                .then(buildSearchIndex)
                .catch((error: unknown) => {
                    indexPromise.current = null;
                    throw error;
                });
        }

        indexPromise.current
            .then((index) => {
                if (!active) return;
                setResults(search(index, query, 5));
                setStatus("ready");
            })
            .catch(() => {
                if (active) setStatus("error");
            });

        return () => { active = false; };
    }, [query, retryVersion]);

    function passageNumbers(passageId: string) {
        const [, book, passage] = passageId.split(".");
        return { book: Number(book), passage: Number(passage) };
    }

    return (
        <section aria-labelledby="passage-search-title" className="mb-12">
            <h2 id="passage-search-title" className="mb-3 text-2xl font-semibold">
                Search the Analects <span lang="zh-Hant">· 搜尋《論語》</span>
            </h2>
            <p id="passage-search-help" className="mb-4 text-sm">
                Search original text, variants, translations, and scholarly notes. Pinyin requires tone marks.
                <span lang="zh-Hant">可搜尋原文、異體字、翻譯與學術註釋；拼音須保留聲調符號。</span>
            </p>
            <div className="flex gap-2">
                <label className="sr-only" htmlFor="passage-search-input">
                    Search the Analects · 搜尋《論語》
                </label>
                <input
                    id="passage-search-input"
                    ref={searchInputRef}
                    type="search"
                    value={query}
                    onChange={(event) => updateQuery(event.target.value)}
                    aria-describedby="passage-search-help"
                    className="min-w-0 flex-1 rounded border px-3 py-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
                    placeholder="學而時習之 · study and practice"
                />
                <button
                    type="button"
                    onClick={() => {
                        searchInputRef.current?.focus();
                        updateQuery("");
                    }}
                    disabled={!query}
                    aria-label="Clear search · 清除搜尋"
                    className="rounded border px-3 py-2 underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-50"
                >
                    Clear · 清除
                </button>
            </div>

            <p className="mt-3 text-sm" role="status" aria-live="polite" aria-atomic="true">
                {status === "loading" && <>Loading search data… <span lang="zh-Hant">正在載入搜尋資料…</span></>}
                {status === "ready" && results.length === 0 && <>No matching passages. <span lang="zh-Hant">找不到符合的章句。</span></>}
                {status === "ready" && results.length > 0 && <>{results.length} results · {results.length} 項結果</>}
                {status === "error" && (
                    <span>
                        Search data could not be loaded. <span lang="zh-Hant">搜尋資料載入失敗。</span>{" "}
                        <button
                            type="button"
                            onClick={retrySearch}
                            className="underline"
                        >
                            Retry · 重試
                        </button>
                    </span>
                )}
            </p>

            {status === "ready" && results.length > 0 && (
                <ol aria-label="Search results · 搜尋結果" className="mt-4 space-y-3">
                    {results.map((result) => {
                        const { book, passage } = passageNumbers(result.passage_id);
                        return (
                            <li key={result.passage_id} className="rounded border p-4">
                                <h3 className="font-medium">
                                    Book {book}, passage {passage}
                                    <span lang="zh-Hant"> · 第 {book} 篇，第 {passage} 章句</span>
                                </h3>
                                <p className="mt-2 text-sm">
                                    {evidenceLabel(result.evidence.field)}
                                </p>
                                <p className="mt-1 leading-relaxed" lang={evidenceLanguage(result.evidence.field)}>
                                    {searchExcerpt(result.evidence.text, query)}
                                </p>
                                {(result.evidence.author || result.evidence.source_title || result.evidence.citation) && (
                                    <p className="mt-2 text-sm">
                                        {result.evidence.author && result.evidence.author !== result.evidence.source_title && (
                                            <>{result.evidence.author}{" · "}</>
                                        )}
                                        {result.evidence.source_title && (
                                            result.evidence.source_url ? (
                                                <a
                                                    className="underline"
                                                    href={result.evidence.source_url}
                                                    target="_blank"
                                                    rel="noreferrer"
                                                >
                                                    {result.evidence.source_title}
                                                </a>
                                            ) : result.evidence.source_title
                                        )}
                                        {result.evidence.source_title && result.evidence.citation && " · "}
                                        {result.evidence.citation}
                                    </p>
                                )}
                                <nav
                                    aria-label={`Read Book ${book}, passage ${passage}`}
                                    className="mt-3 flex gap-4 text-sm"
                                >
                                    {result.has_english_translation && (
                                        <Link className="underline" href={`/en/passage/${result.passage_id}`}>
                                            English
                                        </Link>
                                    )}
                                    <Link
                                        className="underline"
                                        href={`/zh/passage/${result.passage_id}`}
                                        lang="zh-Hant"
                                    >
                                        中文
                                    </Link>
                                </nav>
                            </li>
                        );
                    })}
                </ol>
            )}
        </section>
    );
}
