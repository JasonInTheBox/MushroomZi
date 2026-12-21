import type {
    ChatRequest, ConversationDetail, ConversationList, ConversationSummary, TurnResponse,
} from "./answer-api.generated";

export function conversationClient(baseUrl: string, token: string, signal?: AbortSignal) {
    const root = baseUrl.replace(/\/$/, "") + "/v1/conversations";
    const path = (id: string) => "/" + encodeURIComponent(id);

    async function request<T>(suffix: string, method = "GET", body?: ChatRequest): Promise<T> {
        const response = await fetch(root + suffix, {
            method, signal,
            headers: {
                Authorization: `Bearer ${token}`,
                ...(body && { "Content-Type": "application/json" }),
            },
            body: body && JSON.stringify(body),
        });
        if (!response.ok) {
            throw Object.assign(new Error("Conversation request failed"), { status: response.status });
        }
        return response.status === 204 ? undefined as T : response.json();
    }

    return {
        create: () => request<ConversationSummary>("", "POST"),
        list: () => request<ConversationList>(""),
        open: (id: string) => request<ConversationDetail>(path(id)),
        remove: (id: string) => request<void>(path(id), "DELETE"),
        async send(id: string, body: ChatRequest, retry: boolean) {
            const turns = path(id) + "/turns";
            if (retry) {
                try {
                    return await request<TurnResponse>(turns + path(body.turnId));
                } catch (err) {
                    if (!(err instanceof Error && "status" in err && err.status === 404)) throw err;
                }
            }
            return request<TurnResponse>(turns, "POST", body);
        },
    };
}
