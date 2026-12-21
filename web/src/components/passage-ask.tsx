"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useRef, useState } from "react";
import type { Answer, ChatRequest, ConversationSummary, MessageRecord } from "@/lib/answer-api.generated";
import { conversationClient } from "@/lib/conversation-client";
import { readerAccountsEnabled, useReaderSession } from "@/lib/reader-session";

const answerApiUrl = process.env.NEXT_PUBLIC_ANSWER_API_URL?.trim();
export const privateAskEnabled = Boolean(readerAccountsEnabled && answerApiUrl);

const copy = {
    en: {
        heading: "Ask Mushroom Zi (private beta)",
        label: "Ask a question or follow-up about this passage",
        placeholder: "What does this saying suggest in everyday life?",
        hint: "Up to 500 characters. Answers are grounded in the Chinese original.",
        signIn: "Sign in to ask Mushroom Zi",
        loading: "Checking your session…",
        ask: "Ask",
        cancel: "Cancel",
        newThread: "New thread",
        history: "Recent threads",
        historyHint: "Open a thread to continue it on this passage.",
        empty: "No recent threads.",
        remove: "Delete thread",
        confirm: "Delete this conversation and its messages?",
        retry: "Retry",
        working: "Updating conversations…",
        cancelled: "Request cancelled.",
        thinking: "Drafting and verifying an explanation…",
        youLabel: "You",
        generatedLabel: "Generated commentary",
        citationHeading: "Cited original",
        errors: {
            unauthorized: "Your session expired. Sign in again to continue.",
            forbidden: "Your account is not enabled for the private beta.",
            conflict: "A previous turn is still finishing. Try again in a moment.",
            busy: "Mushroom Zi is handling another request. Try again in a moment.",
            unavailable: "The private assistant is currently unavailable.",
        },
    },
    zh: {
        heading: "詢問蘑菇子（私人測試）",
        label: "針對這則章句提問或追問",
        placeholder: "這句話在日常生活中可以怎樣理解？",
        hint: "最多 500 個字元。回答會根據中文原文核實引文。",
        signIn: "登入以詢問蘑菇子",
        loading: "正在檢查登入狀態…",
        ask: "提問",
        cancel: "取消",
        newThread: "開新對話",
        history: "最近的對話",
        historyHint: "開啟先前的對話，繼續討論本章。",
        empty: "尚無對話。",
        remove: "刪除對話",
        confirm: "確定要刪除此對話及其訊息嗎？",
        retry: "重試",
        working: "正在更新對話…",
        cancelled: "已取消提問。",
        thinking: "正在撰寫並核實引文…",
        youLabel: "你的提問",
        generatedLabel: "AI 生成說明",
        citationHeading: "引用原文",
        errors: {
            unauthorized: "登入狀態已過期，請重新登入。",
            forbidden: "此帳號尚未開通私人測試權限。",
            conflict: "上一則提問仍在處理中，請稍後再試。",
            busy: "系統正在處理其他請求，請稍後再試。",
            unavailable: "私人助理目前無法連線。",
        },
    },
};

type Props = { passageId: string; lang: keyof typeof copy };
type TurnEntry = { turnId: string; question: string; answer: Pick<Answer, "sections" | "citations"> };

function restoreTurns(messages: MessageRecord[]): TurnEntry[] {
    const questions = new Map(messages.filter(m => m.role === "user").map(m => [m.turnId, m.text]));
    return messages.filter(m => m.role === "assistant").map(m => ({
        turnId: m.turnId,
        question: questions.get(m.turnId) ?? "",
        answer: {
            sections: [{
                kind: m.status === "answered" ? "interpretation" : "notice",
                generated: m.status === "answered",
                text: m.text,
                citationIds: m.citations.map(c => c.documentId),
            }],
            citations: m.citations,
        },
    }));
}

const button = "min-h-10 rounded border border-foreground/30 px-3 hover:bg-foreground/5 focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-60";

function isSafeHttpUrl(value: string) {
    return value.startsWith("https://") || value.startsWith("http://");
}

export default function PassageAsk(props: Props) {
    return privateAskEnabled ? <AskPanel {...props} /> : null;
}

function AskPanel({ passageId, lang }: Props) {
    const session = useReaderSession();
    const labels = copy[lang];
    return (
        <section aria-labelledby="passage-ask-heading" className="mt-8 border-t border-foreground/20 pt-5 text-sm">
            <h2 id="passage-ask-heading" className="mb-3 text-lg font-medium">{labels.heading}</h2>
            {session === undefined ? <p role="status">{labels.loading}</p> : session ? (
                <AskThread
                    key={`${session.user.id}:${passageId}`}
                    accessToken={session.access_token}
                    passageId={passageId}
                    lang={lang}
                    labels={labels}
                />
            ) : (
                <Link className="underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-2" href="/#account">
                    {labels.signIn}
                </Link>
            )}
        </section>
    );
}

function AskThread({
    accessToken,
    passageId,
    lang,
    labels,
}: {
    accessToken: string;
    passageId: string;
    lang: keyof typeof copy;
    labels: (typeof copy)[keyof typeof copy];
}) {
    const [conversationId, setConversationId] = useState<string | null>(null);
    const [turns, setTurns] = useState<TurnEntry[]>([]);
    const [question, setQuestion] = useState("");
    const [activity, setActivity] = useState<"ask" | "manage" | null>(null);
    const [notice, setNotice] = useState("");
    const [history, setHistory] = useState<ConversationSummary[] | null>(null);
    const [pending, setPending] = useState<ChatRequest | null>(null);
    const controllerRef = useRef<AbortController | null>(null);
    const busy = activity !== null;
    const retry = pending?.question === question.trim() && pending.locale === lang;

    useEffect(() => {
        return () => controllerRef.current?.abort();
    }, []);

    function showThread(id: string | null, messages: MessageRecord[] = []) {
        setConversationId(id);
        setTurns(restoreTurns(messages));
        setHistory(null);
        setPending(null);
        setNotice("");
        setQuestion("");
    }

    async function run(action: "ask" | "manage", work: (client: ReturnType<typeof conversationClient>) => Promise<void>) {
        if (controllerRef.current || !answerApiUrl) return;
        const controller = new AbortController();
        controllerRef.current = controller;
        setActivity(action);
        setNotice("");
        try {
            await work(conversationClient(answerApiUrl, accessToken, controller.signal));
        } catch (err) {
            const status = err instanceof Error && "status" in err ? err.status : 0;
            if (controller.signal.aborted) setNotice(labels.cancelled);
            else if (status === 401) setNotice(labels.errors.unauthorized);
            else if (status === 403) setNotice(labels.errors.forbidden);
            else if (status === 409) setNotice(labels.errors.conflict);
            else if (status === 429) setNotice(labels.errors.busy);
            else setNotice(labels.errors.unavailable);
        } finally {
            controllerRef.current = null;
            setActivity(null);
        }
    }

    function submit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const trimmed = question.trim();
        if (!trimmed) return;
        void run("ask", async client => {
            const cid = conversationId ?? (await client.create()).id;
            setConversationId(cid);
            const body = retry && pending ? pending : {
                turnId: crypto.randomUUID(), question: trimmed, locale: lang, activePassageId: passageId,
            };
            setPending(body);
            const answer = await client.send(cid, body, retry);
            setTurns(prev => [...prev, { turnId: answer.turnId, question: trimmed, answer }]);
            setPending(null);
            setHistory(null);
            setQuestion("");
        });
    }

    function removeThread() {
        if (!conversationId || !window.confirm(labels.confirm)) return;
        void run("manage", async client => {
            await client.remove(conversationId);
            showThread(null);
        });
    }

    return (
        <div className="space-y-4">
            <div className="flex flex-wrap gap-2">
                <button type="button" className={button} disabled={busy} aria-expanded={history !== null}
                    onClick={() => history ? setHistory(null) : void run("manage", async client => {
                        setHistory((await client.list()).conversations);
                    })}>{labels.history}</button>
                {conversationId && <>
                    <button type="button" className={button} disabled={busy}
                        onClick={() => showThread(null)}>{labels.newThread}</button>
                    <button type="button" className={button} disabled={busy}
                        onClick={removeThread}>{labels.remove}</button>
                </>}
            </div>
            {history && <div className="space-y-2">
                <p>{history.length ? labels.historyHint : labels.empty}</p>
                {history.map(item => (
                    <button type="button" key={item.id} disabled={busy} className={button}
                        aria-current={item.id === conversationId}
                        onClick={() => void run("manage", async client => {
                            const detail = await client.open(item.id);
                            showThread(detail.id, detail.messages);
                        })}>
                        {new Date(item.updatedAt).toLocaleString(lang)} · {item.id.slice(0, 6)}
                    </button>
                ))}
            </div>}
            {turns.length > 0 && (
                <div className="space-y-4">
                    {turns.map((turn) => (
                        <div key={turn.turnId} className="space-y-3 rounded border border-foreground/20 p-4">
                            <div className="space-y-1">
                                <p className="text-xs uppercase tracking-wide opacity-75">{labels.youLabel}</p>
                                <p className="font-medium leading-relaxed">{turn.question}</p>
                            </div>
                            <div className="border-t border-foreground/15 pt-3 space-y-3">
                                {turn.answer.sections.map((section, idx) => (
                                    <div key={`${section.kind}-${idx}`} className="space-y-1">
                                        {section.generated && (
                                            <p className="text-xs uppercase tracking-wide opacity-75">
                                                {labels.generatedLabel}
                                            </p>
                                        )}
                                        <p className="leading-relaxed">{section.text}</p>
                                    </div>
                                ))}
                                {turn.answer.citations.length > 0 && (
                                    <div className="border-t border-foreground/15 pt-3 space-y-2">
                                        <p className="text-xs uppercase tracking-wide opacity-75">{labels.citationHeading}</p>
                                        {turn.answer.citations.map((citation) => (
                                            <blockquote key={citation.documentId} className="space-y-1">
                                                <p lang="zh-Hant" className="text-base leading-relaxed">
                                                    {citation.quote}
                                                </p>
                                                <footer className="text-xs opacity-80">
                                                    {isSafeHttpUrl(citation.sourceUrl) ? (
                                                        <a
                                                            className="underline"
                                                            href={citation.sourceUrl}
                                                            target="_blank"
                                                            rel="noreferrer"
                                                        >
                                                            {citation.sourceTitle} · {citation.locator}
                                                        </a>
                                                    ) : (
                                                        <span>{citation.sourceTitle} · {citation.locator}</span>
                                                    )}
                                                </footer>
                                            </blockquote>
                                        ))}
                                    </div>
                                )}
                            </div>
                        </div>
                    ))}
                </div>
            )}

            <form onSubmit={submit} className="space-y-3">
                <label className="block" htmlFor="passage-ask-input">{labels.label}</label>
                <textarea
                    id="passage-ask-input"
                    aria-describedby="passage-ask-hint"
                    rows={3}
                    maxLength={500}
                    placeholder={labels.placeholder}
                    className="block w-full rounded border border-foreground/30 bg-background p-2 focus-visible:outline-2 focus-visible:outline-offset-2"
                    value={question}
                    readOnly={busy}
                    onChange={(event) => {
                        setQuestion(event.target.value);
                        setNotice("");
                    }}
                />
                <p id="passage-ask-hint">{labels.hint}</p>
                <div className="flex flex-wrap gap-2">
                    <button className={button} type="submit" disabled={busy || !question.trim()}>
                        {retry ? labels.retry : labels.ask}
                    </button>
                    {activity === "ask" && (
                        <button
                            className={button}
                            type="button"
                            onClick={() => controllerRef.current?.abort()}
                        >
                            {labels.cancel}
                        </button>
                    )}
                </div>
            </form>

            <p role="status">{activity === "ask" ? labels.thinking : busy ? labels.working : notice}</p>
        </div>
    );
}
