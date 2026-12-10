import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, NO_RESPONSE } from "../api/http";
import { type Consent, type ConsentChoice, type Message, publicApi } from "../api/public";

type Session = { token: string; conversationId: string; agentName: string };

export type ChatState =
  | { phase: "starting" }
  | { phase: "unavailable"; reason: string }
  | {
      phase: "ready";
      agentName: string;
      messages: Message[];
      consent: Consent;
      sending: boolean;
      error: string | null;
    };

export const CONSENT_GIVEN_MESSAGE = "I've shared my email and agreed to be contacted.";

const storageKey = (org: string, agent: string) => `founding.chat.${org}.${agent}`;

function loadSession(key: string): Session | null {
  try {
    const raw = sessionStorage.getItem(key);
    return raw ? (JSON.parse(raw) as Session) : null;
  } catch {
    return null;
  }
}

function trySaveSession(key: string, session: Session | null) {
  try {
    if (session) sessionStorage.setItem(key, JSON.stringify(session));
    else sessionStorage.removeItem(key);
  } catch {}
}

async function newSession(org: string, agent: string): Promise<Session> {
  const { token, agent_name } = await publicApi.visitorToken(org, agent);
  const { id } = await publicApi.startConversation(token);
  return { token, conversationId: id, agentName: agent_name };
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

const STILL_ANSWERING_FIRST_COPY = 409;
const isRetryable = (error: unknown) =>
  error instanceof ApiError && (error.status === STILL_ANSWERING_FIRST_COPY || error.status === NO_RESPONSE);

const sessionIsGone = (error: unknown) =>
  error instanceof ApiError && (error.status === 401 || error.status === 404);

const RETRY_DELAYS_MS = [1000, 2000, 4000, 8000];

export function userMessage(content: string): Message {
  return {
    role: "user",
    content,
    citations: [],
    intent: null,
    grounding: null,
    requests_consent: false,
    consent_text: null,
  };
}

function describe(error: unknown): string {
  if (!(error instanceof ApiError)) return "Something went wrong. Please try again.";
  if (error.status === 401) return "This chat has expired. Start a new conversation to continue.";
  return error.message;
}

export function useChat(org: string, agent: string) {
  const key = storageKey(org, agent);
  const [state, setState] = useState<ChatState>({ phase: "starting" });
  const session = useRef<Session | null>(null);

  const start = useCallback(
    async (fresh: boolean) => {
      session.current = null;
      setState({ phase: "starting" });
      try {
        const saved = fresh ? null : loadSession(key);
        if (saved) {
          try {
            const [messages, consent] = await Promise.all([
              publicApi.messages(saved.token, saved.conversationId),
              publicApi.consent(saved.token, saved.conversationId),
            ]);
            session.current = saved;
            setState({ phase: "ready", agentName: saved.agentName, messages, consent, sending: false, error: null });
            return;
          } catch (error) {
            if (!sessionIsGone(error)) throw error;
          }
        }
        const created = await newSession(org, agent);
        const consent = await publicApi.consent(created.token, created.conversationId);
        session.current = created;
        trySaveSession(key, created);
        setState({
          phase: "ready",
          agentName: created.agentName,
          messages: [],
          consent,
          sending: false,
          error: null,
        });
      } catch (error) {
        session.current = null;
        trySaveSession(key, null);
        const reason =
          error instanceof ApiError && error.status === 404
            ? "This assistant isn't available."
            : describe(error);
        setState({ phase: "unavailable", reason });
      }
    },
    [org, agent, key],
  );

  useEffect(() => {
    void start(false);
  }, [start]);

  const send = useCallback(async (text: string) => {
    const current = session.current;
    if (!current) return;
    const idSharedByAllRetries = crypto.randomUUID();
    setState((s) =>
      s.phase === "ready"
        ? { ...s, messages: [...s.messages, userMessage(text)], sending: true, error: null }
        : s,
    );

    const stillCurrent = () => session.current === current;

    for (let attempt = 0; ; attempt++) {
      try {
        const turn = await publicApi.send(current.token, current.conversationId, idSharedByAllRetries, text);
        if (!stillCurrent()) return;
        setState((s) =>
          s.phase === "ready" ? { ...s, messages: [...s.messages, turn.reply], sending: false } : s,
        );
        return;
      } catch (error) {
        const delay = RETRY_DELAYS_MS[attempt];
        if (!stillCurrent()) return;
        if (isRetryable(error) && delay !== undefined) {
          await sleep(delay);
          continue;
        }
        const withoutUnanswered = (messages: Message[]) => messages.slice(0, -1);
        setState((s) =>
          s.phase === "ready"
            ? { ...s, messages: withoutUnanswered(s.messages), sending: false, error: describe(error) }
            : s,
        );
        throw error;
      }
    }
  }, []);

  const decideConsent = useCallback(
    async (choice: ConsentChoice) => {
      const current = session.current;
      if (!current) return;
      const consent = await publicApi.decideConsent(current.token, current.conversationId, choice);
      if (session.current !== current) return;
      setState((s) => (s.phase === "ready" ? { ...s, consent } : s));
      if (choice.decision === "given") await send(CONSENT_GIVEN_MESSAGE);
    },
    [send],
  );

  return { state, send, decideConsent, restart: () => start(true) };
}
