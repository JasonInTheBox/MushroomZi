import type { AnswerStreamEvent, QuestionRequest } from "./answer-api.generated";
import { streamAnswerRequest } from "./answer-stream.mjs";

export type {
  Answer,
  AnswerStreamEvent,
  ApiError,
  Citation,
  ErrorEvent,
  FinalEvent,
  ProgressEvent,
  QuestionRequest,
  Section,
} from "./answer-api.generated";

export interface StreamAnswerOptions {
  baseUrl: string;
  token?: string;
  request: QuestionRequest;
  signal?: AbortSignal;
  fetchImpl?: typeof fetch;
}

export function streamAnswer(options: StreamAnswerOptions): AsyncGenerator<AnswerStreamEvent, void, unknown> {
  return streamAnswerRequest(options) as AsyncGenerator<AnswerStreamEvent, void, unknown>;
}
