"use client";

import { type FormEvent, useState } from "react";
import SavedBookmarks from "@/components/saved-bookmarks";
import { ContinueReading } from "@/components/reading-progress";
import type { ReaderPassageLinks } from "@/lib/content";
import { getReaderClient, useReaderSession } from "@/lib/reader-session";

const button = "min-h-10 rounded border border-foreground/30 px-3 hover:bg-foreground/5 focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-60";
const input = "mt-1 min-h-10 w-full rounded border border-foreground/30 bg-background px-2 focus-visible:outline-2 focus-visible:outline-offset-2";

export default function ReaderAccount({ passages }: { passages: ReaderPassageLinks }) {
    const session = useReaderSession();
    const [busy, setBusy] = useState(false);
    const [message, setMessage] = useState("");

    async function run(action: () => Promise<string>) {
        setBusy(true);
        setMessage("");
        try {
            setMessage(await action());
        } catch {
            setMessage("Could not reach reader accounts. Try again.");
        } finally {
            setBusy(false);
        }
    }

    function submit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const signup = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "signup";
        const form = new FormData(event.currentTarget);
        const credentials = {
            email: String(form.get("email") ?? "").trim(),
            password: String(form.get("password") ?? ""),
        };
        const auth = getReaderClient().auth;
        void run(async () => {
            if (signup) {
                const { data, error } = await auth.signUp(credentials);
                if (error) return error.message;
                return data.session ? "" : "Check your email to confirm your account.";
            }
            const { error } = await auth.signInWithPassword(credentials);
            return error?.message ?? "";
        });
    }

    return (
        <section id="account" aria-labelledby="account-heading" className="mb-10 scroll-mt-6 border-y border-foreground/20 py-5">
            <h2 id="account-heading" className="mb-3 text-lg font-medium">Reader account</h2>
            {session === undefined ? <p role="status" className="text-sm">Checking sign-in…</p> : session ? (
                <>
                    <div className="flex flex-wrap items-center gap-3 text-sm">
                        <p className="min-w-0 break-all">Signed in as {session.user.email}</p>
                        <button className={button} disabled={busy} onClick={() => void run(async () => {
                            const { error } = await getReaderClient().auth.signOut({ scope: "local" });
                            return error?.message ?? "";
                        })}>Sign out</button>
                    </div>
                    <ContinueReading key={`progress:${session.user.id}`} userId={session.user.id} passages={passages} />
                    <SavedBookmarks key={session.user.id} userId={session.user.id} passages={passages} />
                </>
            ) : (
                <form onSubmit={submit} className="space-y-3 text-sm">
                    <div className="grid gap-3 sm:max-w-lg sm:grid-cols-2">
                        <label>Email<input className={input} type="email" name="email" autoComplete="email" required /></label>
                        <label>Password<input className={input} type="password" name="password" autoComplete="current-password" required /></label>
                    </div>
                    <div className="flex flex-wrap gap-2">
                        <button className={button} disabled={busy} type="submit">Sign in</button>
                        <button className={button} disabled={busy} type="submit" value="signup">Create account</button>
                    </div>
                </form>
            )}
            {message && <p className="mt-3 text-sm" role="status">{message}</p>}
        </section>
    );
}
