"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getReaderClient, readerAccountsEnabled, useReaderSession } from "@/lib/reader-session";

const copy = {
    en: {
        signIn: "Sign in to bookmark",
        loading: "Checking bookmark…",
        save: "Save bookmark",
        remove: "Remove bookmark",
        loadError: "Could not load bookmark. Reload the page to try again.",
        writeError: "Could not update bookmark. Try again.",
    },
    zh: {
        signIn: "登入以使用書籤",
        loading: "正在查看書籤…",
        save: "儲存書籤",
        remove: "移除書籤",
        loadError: "無法載入書籤。請重新載入頁面。",
        writeError: "無法更新書籤。請再試一次。",
    },
};

type Props = { passageId: string; lang: keyof typeof copy };

export default function PassageBookmark(props: Props) {
    return readerAccountsEnabled ? <BookmarkPanel {...props} /> : null;
}

function BookmarkPanel({ passageId, lang }: Props) {
    const session = useReaderSession();
    const labels = copy[lang];
    return (
        <div className="mb-8 text-sm">
            {session === undefined ? <p role="status">{labels.loading}</p> : session ? (
                <BookmarkButton key={`${session.user.id}:${passageId}`} userId={session.user.id} passageId={passageId} labels={labels} />
            ) : (
                <Link className="underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-2" href="/#account">{labels.signIn}</Link>
            )}
        </div>
    );
}

function BookmarkButton({ userId, passageId, labels }: {
    userId: string;
    passageId: string;
    labels: (typeof copy)[keyof typeof copy];
}) {
    const [saved, setSaved] = useState<boolean>();
    const [failed, setFailed] = useState(false);
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        let active = true;
        async function load() {
            const { data, error } = await getReaderClient().from("bookmarks")
                .select("passage_id").eq("user_id", userId).eq("passage_id", passageId).maybeSingle();
            if (!active) return;
            if (error) setFailed(true);
            else setSaved(Boolean(data));
        }
        void load();
        return () => { active = false; };
    }, [passageId, userId]);

    if (saved === undefined) return <p role="status">{failed ? labels.loadError : labels.loading}</p>;

    async function toggle() {
        setBusy(true);
        setFailed(false);
        const table = getReaderClient().from("bookmarks");
        const { error } = saved
            ? await table.delete().eq("user_id", userId).eq("passage_id", passageId)
            : await table.insert({ user_id: userId, passage_id: passageId });
        if (error && (saved || error.code !== "23505")) setFailed(true);
        else setSaved(!saved);
        setBusy(false);
    }

    return (
        <>
            <button type="button" onClick={() => void toggle()} disabled={busy}
                className="min-h-10 rounded border border-foreground/30 px-3 hover:bg-foreground/5 focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-60">
                {saved ? labels.remove : labels.save}
            </button>
            {failed && <p role="status" className="mt-2">{labels.writeError}</p>}
        </>
    );
}
