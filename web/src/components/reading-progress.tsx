"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import type { ReaderPassageLinks } from "@/lib/content";
import { getReaderClient, readerAccountsEnabled, useReaderSession } from "@/lib/reader-session";

type Language = "en" | "zh";
type Position = { passageId: string; lang: Language };
const pendingVisits = new Map<string, Promise<boolean>>();
const copy = {
    en: {
        saving: "Saving reading position…",
        saved: "Reading position saved.",
        failed: "Could not save your reading position. Reload to try again.",
    },
    zh: {
        saving: "正在儲存閱讀進度…",
        saved: "已儲存閱讀進度。",
        failed: "無法儲存閱讀進度。請重新載入頁面。",
    },
};

function recordVisit(userId: string, passageId: string, lang: Language) {
    // Keep rapid visits in one tab in order, and let the homepage wait for the latest save.
    const visit = Promise.resolve(pendingVisits.get(userId)).then(async () => {
        const { error } = await getReaderClient().rpc("record_reading_progress", {
            p_user_id: userId, p_passage_id: passageId, p_language: lang,
        });
        return !error;
    }).catch(() => false);
    pendingVisits.set(userId, visit);
    void visit.then(() => {
        if (pendingVisits.get(userId) === visit) pendingVisits.delete(userId);
    });
    return visit;
}

export function ReadingVisit(props: Position) {
    return readerAccountsEnabled ? <SignedInVisit {...props} /> : null;
}

function SignedInVisit(props: Position) {
    const session = useReaderSession();
    return session ? <VisitStatus key={`${session.user.id}:${props.lang}:${props.passageId}`} userId={session.user.id} {...props} /> : null;
}

function VisitStatus({ userId, passageId, lang }: Position & { userId: string }) {
    const [saved, setSaved] = useState<boolean>();
    useEffect(() => {
        let active = true;
        void recordVisit(userId, passageId, lang).then((ok) => {
            if (active) setSaved(ok);
        });
        return () => { active = false; };
    }, [userId, passageId, lang]);
    const labels = copy[lang];
    return <p role="status" className="mb-4 text-sm">{saved === undefined ? labels.saving : saved ? labels.saved : labels.failed}</p>;
}

type Resume = { href: string; reference: string };

export function ContinueReading({ userId, passages }: { userId: string; passages: ReaderPassageLinks }) {
    const [resume, setResume] = useState<Resume | null>();
    const [failed, setFailed] = useState(false);

    useEffect(() => {
        const controller = new AbortController();
        async function load() {
            await pendingVisits.get(userId);
            if (controller.signal.aborted) return;
            const { data, error } = await getReaderClient().from("reading_progress")
                .select("passage_id, language")
                .eq("user_id", userId)
                .order("updated_at", { ascending: false }).order("book_id")
                .abortSignal(controller.signal);
            if (controller.signal.aborted) return;
            if (error) {
                setFailed(true);
                return;
            }
            const position = data.find((row) => Boolean(passages[row.passage_id]));
            if (position) {
                const passage = passages[position.passage_id];
                const lang = position.language === "en" && passage.hasEnglish ? "en" : "zh";
                setResume({ href: `/${lang}/passage/${position.passage_id}`, reference: passage.reference });
            } else {
                setResume(null);
            }
        }
        void load();
        return () => controller.abort();
    }, [userId, passages]);

    return (
        <section aria-labelledby="continue-reading-heading" className="mt-5 text-sm">
            <h3 id="continue-reading-heading" className="mb-2 text-base font-medium">Continue reading</h3>
            {resume === undefined ? <p role="status">{failed ? "Could not load your reading position. Reload to try again." : "Loading your reading position…"}</p> :
                resume ? (
                    <Link href={resume.href} className="underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-2">
                        Analects {resume.reference}
                    </Link>
                ) : <p>Open a passage to start tracking your reading.</p>}
        </section>
    );
}
