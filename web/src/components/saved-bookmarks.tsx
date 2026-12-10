"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getReaderClient } from "@/lib/reader-session";

export type BookmarkPassages = Record<string, { reference: string; hasEnglish: boolean }>;

export default function SavedBookmarks({ userId, passages }: {
    userId: string;
    passages: BookmarkPassages;
}) {
    const [ids, setIds] = useState<string[] | null>();

    useEffect(() => {
        const controller = new AbortController();
        async function load() {
            const { data, error } = await getReaderClient().from("bookmarks")
                .select("passage_id")
                .eq("user_id", userId)
                .order("created_at", { ascending: false })
                .order("passage_id")
                .abortSignal(controller.signal);
            if (!controller.signal.aborted) {
                setIds(error ? null : data.map((row) => row.passage_id));
            }
        }
        void load();
        return () => controller.abort();
    }, [userId]);

    return (
        <section aria-labelledby="saved-bookmarks-heading" className="mt-5 text-sm">
            <h3 id="saved-bookmarks-heading" className="mb-2 text-base font-medium">Saved bookmarks</h3>
            {ids === undefined ? <p role="status">Loading saved bookmarks…</p> :
                ids === null ? <p role="status">Could not load saved bookmarks. Reload to try again.</p> :
                ids.length === 0 ? <p>No saved bookmarks yet.</p> : (
                    <ul className="divide-y divide-foreground/15">
                        {ids.map((id) => {
                            const passage = passages[id];
                            if (!passage) return <li key={id} className="py-2 break-words">{id} · Passage unavailable</li>;
                            const { reference, hasEnglish } = passage;
                            return (
                                <li key={id} className="flex flex-wrap items-center justify-between gap-x-4">
                                    <span>Analects {reference}</span>
                                    <span className="flex gap-4">
                                        {hasEnglish && (
                                            <Link className="py-2 underline underline-offset-4" href={`/en/passage/${id}`}
                                                aria-label={`Analects ${reference} in English`}>English</Link>
                                        )}
                                        <Link className="py-2 underline underline-offset-4" href={`/zh/passage/${id}`}
                                            lang="zh-Hant" aria-label={`論語 ${reference}（中文）`}>中文</Link>
                                    </span>
                                </li>
                            );
                        })}
                    </ul>
                )}
        </section>
    );
}
