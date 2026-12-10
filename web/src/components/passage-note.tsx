"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";
import { getReaderClient, readerAccountsEnabled, useReaderSession } from "@/lib/reader-session";

const copy = {
    en: {
        heading: "Private note",
        label: "Your note",
        signIn: "Sign in to write a note",
        hint: "Up to 4,000 characters.",
        loading: "Loading your note…",
        loadError: "Could not load your note. Reload to try again.",
        save: "Save note",
        saved: "Note saved.",
        saveError: "Could not save your note. Try again.",
        remove: "Delete note",
        confirmDelete: "Delete your note on this passage?",
        deleted: "Note deleted.",
        deleteError: "Could not delete your note. Try again.",
    },
    zh: {
        heading: "私人筆記",
        label: "你的筆記",
        signIn: "登入以撰寫筆記",
        hint: "最多 4,000 個字元。",
        loading: "正在載入筆記…",
        loadError: "無法載入筆記。請重新載入頁面。",
        save: "儲存筆記",
        saved: "已儲存筆記。",
        saveError: "無法儲存筆記。請再試一次。",
        remove: "刪除筆記",
        confirmDelete: "要刪除這則章句筆記嗎？",
        deleted: "已刪除筆記。",
        deleteError: "無法刪除筆記。請再試一次。",
    },
};

type Props = { passageId: string; lang: keyof typeof copy };
const button = "min-h-10 rounded border border-foreground/30 px-3 hover:bg-foreground/5 focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-60";

export default function PassageNote(props: Props) {
    return readerAccountsEnabled ? <NotePanel {...props} /> : null;
}

function NotePanel({ passageId, lang }: Props) {
    const session = useReaderSession();
    const labels = copy[lang];
    return (
        <section aria-labelledby="passage-note-heading" className="mt-8 border-t border-foreground/20 pt-5 text-sm">
            <h2 id="passage-note-heading" className="mb-3 text-lg font-medium">{labels.heading}</h2>
            {session === undefined ? <p role="status">{labels.loading}</p> : session ? (
                <NoteEditor key={`${session.user.id}:${passageId}`} userId={session.user.id} passageId={passageId} labels={labels} />
            ) : (
                <Link className="underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-2" href="/#account">{labels.signIn}</Link>
            )}
        </section>
    );
}

function NoteEditor({ userId, passageId, labels }: {
    userId: string;
    passageId: string;
    labels: (typeof copy)[keyof typeof copy];
}) {
    const [saved, setSaved] = useState<string>();
    const [draft, setDraft] = useState("");
    const [busy, setBusy] = useState(false);
    const [message, setMessage] = useState("");

    useEffect(() => {
        const controller = new AbortController();
        async function load() {
            const { data, error } = await getReaderClient().from("notes")
                .select("body").eq("user_id", userId).eq("passage_id", passageId)
                .abortSignal(controller.signal).maybeSingle();
            if (controller.signal.aborted) return;
            if (error) {
                setMessage(labels.loadError);
                return;
            }
            const body = data?.body ?? "";
            setSaved(body);
            setDraft(body);
        }
        void load();
        return () => controller.abort();
    }, [userId, passageId, labels.loadError]);

    if (saved === undefined) return <p role="status">{message || labels.loading}</p>;

    async function write(body: string) {
        setBusy(true);
        setMessage("");
        const table = getReaderClient().from("notes");
        const { error } = body
            ? await table.upsert({ user_id: userId, passage_id: passageId, body }, { onConflict: "user_id,passage_id" })
            : await table.delete().eq("user_id", userId).eq("passage_id", passageId);
        if (error) {
            setMessage(body ? labels.saveError : labels.deleteError);
        } else {
            setSaved(body);
            setDraft(body);
            setMessage(body ? labels.saved : labels.deleted);
        }
        setBusy(false);
    }

    function save(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (!busy && draft.trim() && draft !== saved) void write(draft);
    }

    return (
        <form onSubmit={save} className="space-y-3">
            <label className="block" htmlFor="passage-note-body">{labels.label}</label>
            <textarea id="passage-note-body" aria-describedby="passage-note-hint" rows={4} maxLength={4000}
                className="block w-full rounded border border-foreground/30 bg-background p-2 focus-visible:outline-2 focus-visible:outline-offset-2"
                value={draft} readOnly={busy} onChange={(event) => {
                    setDraft(event.target.value);
                    setMessage("");
                }} />
            <p id="passage-note-hint">{labels.hint}</p>
            <div className="flex flex-wrap gap-2">
                <button className={button} type="submit" disabled={busy || !draft.trim() || draft === saved}>{labels.save}</button>
                {saved && (
                    <button className={button} type="button" disabled={busy} onClick={() => {
                        if (window.confirm(labels.confirmDelete)) void write("");
                    }}>{labels.remove}</button>
                )}
            </div>
            <p role="status">{message}</p>
        </form>
    );
}
