"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { type Answer, type ProgressEvent, streamAnswer } from "@/lib/answer-client";
import { readerAccountsEnabled, useReaderSession } from "@/lib/reader-session";

const answerApiUrl = process.env.NEXT_PUBLIC_ANSWER_API_URL?.trim();
export const privateAskEnabled = Boolean(readerAccountsEnabled && answerApiUrl);

const copy = {
    en: {
        heading: "Ask Mushroom Zi (private beta)",
        label: "Ask a question about this passage",
        placeholder: "What does this saying suggest in everyday life?",
        hint: "Up to 500 characters. Answers are grounded in the Chinese original.",
        signIn: "Sign in to ask Mushroom Zi",
        loading: "Checking your session…",
        ask: "Ask",
        cancel: "Cancel",
        cancelled: "Request cancelled.",
        generatedLabel: "Generated commentary",
        citationHeading: "Cited original",
        stages: {
            retrieving: "Searching passages…",
            generating: "Drafting an explanation…",
            reviewing: "Verifying quote and attribution…",
        },
        errors: {
            unauthorized: "Your session expired. Sign in again to continue.",
            forbidden: "Your account is not enabled for the private beta.",
            busy: "Mushroom Zi is handling another request. Try again in a moment.",
            unavailable: "The private assistant is currently unavailable.",
        },
    },
    zh: {
        heading: "詢問蘑菇子（私人測試）",
        label: "針對這則章句提問",
        placeholder: "這句話在日常生活中可以怎樣理解？",
        hint: "最多 500 個字元。回答會根據中文原文核實引文。",
        signIn: "登入以詢問蘑菇子",
        loading: "正在檢查登入狀態…",
        ask: "提問",
        cancel: "取消",
        cancelled: "已取消提問。",
        generatedLabel: "AI 生成說明",
        citationHeading: "引用原文",
        stages: {
            retrieving: "正在檢索章句…",
            generating: "正在撰寫說明…",
            reviewing: "正在核實引文與出處…",
        },
        errors: {
            unauthorized: "登入狀態已過期，請重新登入。",
            forbidden: "此帳號尚未開通私人測試權限。",
            busy: "系統正在處理其他請求，請稍後再試。",
            unavailable: "私人助理目前無法連線。",
        },
    },
};

type Props = { passageId: string; lang: keyof typeof copy };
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
                <AskForm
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

function AskForm({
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
    const [question, setQuestion] = useState("");
    const [stage, setStage] = useState<ProgressEvent["stage"] | null>(null);
    const [answer, setAnswer] = useState<Answer | null>(null);
    const [notice, setNotice] = useState("");
    const controllerRef = useRef<AbortController | null>(null);

    useEffect(() => {
        return () => controllerRef.current?.abort();
    }, []);

    const busy = stage !== null;

    async function submit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const trimmed = question.trim();
        if (busy || !trimmed || !answerApiUrl) return;

        const controller = new AbortController();
        controllerRef.current = controller;
        setAnswer(null);
        setNotice("");
        setStage("generating");

        try {
            for await (const item of streamAnswer({
                baseUrl: answerApiUrl,
                token: accessToken,
                request: { question: trimmed, locale: lang, activePassageId: passageId },
                signal: controller.signal,
            })) {
                if (item.event === "progress") {
                    setStage(item.stage);
                } else if (item.event === "final") {
                    setAnswer(item.response);
                } else if (item.event === "error") {
                    setNotice(labels.errors.unavailable);
                }
            }
        } catch (err) {
            if (controller.signal.aborted) {
                setNotice(labels.cancelled);
            } else {
                const status = typeof err === "object" && err && "status" in err ? Number(err.status) : 0;
                if (status === 401) setNotice(labels.errors.unauthorized);
                else if (status === 403) setNotice(labels.errors.forbidden);
                else if (status === 429) setNotice(labels.errors.busy);
                else setNotice(labels.errors.unavailable);
            }
        } finally {
            if (controllerRef.current === controller) {
                controllerRef.current = null;
            }
            setStage(null);
        }
    }

    return (
        <div className="space-y-4">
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
                        {labels.ask}
                    </button>
                    {busy && (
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

            <p role="status">{stage ? labels.stages[stage] : notice}</p>

            {answer && (
                <div className="space-y-3 rounded border border-foreground/20 p-4">
                    {answer.sections.map((section, idx) => (
                        <div key={`${section.kind}-${idx}`} className="space-y-1">
                            {section.generated && (
                                <p className="text-xs uppercase tracking-wide opacity-75">
                                    {labels.generatedLabel}
                                </p>
                            )}
                            <p className="leading-relaxed">{section.text}</p>
                        </div>
                    ))}
                    {answer.citations.length > 0 && (
                        <div className="border-t border-foreground/15 pt-3 space-y-2">
                            <p className="text-xs uppercase tracking-wide opacity-75">{labels.citationHeading}</p>
                            {answer.citations.map((citation) => (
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
            )}
        </div>
    );
}
