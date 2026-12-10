// Chat session state for one Visitor and one Agent.
//
// - The token and Conversation id live in sessionStorage, so a page refresh keeps the chat
//   (the API only lets the token that started a Conversation read it).
// - Each message gets a client_message_id once. Retries reuse it, so the API answers it at most
//   once even if the first request did reach the server (see the API's idempotency rules).

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, type Message, publicApi } from "../api/public";

type Session = { token: string; conversationId: string; agentName: string };

export type ChatState =
  | { phase: "starting" }
  | { phase: "unavailable"; reason: string }
  | { phase: "ready"; agentName: string; messages: Message[]; sending: boolean; error: string | null };

const storageKey = (org: string, agent: string) => `founding.chat.${org}.${agent}`;

function loadSession(key: string): Session | null {
  try {
    const raw = sessionStorage.getItem(key);
    return raw ? (JSON.parse(raw) as Session) : null;
  } catch {
    return null; // storage blocked or corrupt: start a new chat
  }
}

function saveSession(key: string, session: Session | null) {
  try {
    if (session) sessionStorage.setItem(key, JSON.stringify(session));
    else sessionStorage.removeItem(key);
  } catch {
    // Without storage the chat still works; it just won't survive a refresh.
  }
}

async function newSession(org: string, agent: string): Promise<Session> {
  const { token, agent_name } = await publicApi.visitorToken(org, agent);
  const { id } = await publicApi.startConversation(token);
  return { token, conversationId: id, agentName: agent_name };
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** 409: the first copy is still being answered. 0: no response, the request may have landed. */
const isRetryable = (error: unknown) =>
  error instanceof ApiError && (error.status === 409 || error.status === 0);

const RETRY_DELAYS_MS = [1000, 2000, 4000, 8000];

export function userMessage(content: string): Message {
  return { role: "user", content, citations: [], intent: null, grounding: null, requests_consent: false };
}

function describe(error: unknown): string {
  if (!(error instanceof ApiError)) return "Something went wrong. Please try again.";
  if (error.status === 401) return "This chat has expired. Start a new conversation to continue.";
  return error.message; // the API's messages (too long, conversation full, ...) are written for people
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
            const messages = await publicApi.messages(saved.token, saved.conversationId);
            session.current = saved;
            setState({ phase: "ready", agentName: saved.agentName, messages, sending: false, error: null });
            return;
          } catch (error) {
            // Expired token or a Conversation from an old database: start over. Anything else is real.
            if (!(error instanceof ApiError && (error.status === 401 || error.status === 404))) throw error;
          }
        }
        const created = await newSession(org, agent);
        session.current = created;
        saveSession(key, created);
        setState({ phase: "ready", agentName: created.agentName, messages: [], sending: false, error: null });
      } catch (error) {
        session.current = null;
        saveSession(key, null);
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
    const clientMessageId = crypto.randomUUID();
    setState((s) =>
      s.phase === "ready"
        ? { ...s, messages: [...s.messages, userMessage(text)], sending: true, error: null }
        : s,
    );

    // If the Visitor starts a new conversation meanwhile, this reply belongs to the old one.
    const stillCurrent = () => session.current === current;

    for (let attempt = 0; ; attempt++) {
      try {
        const turn = await publicApi.send(current.token, current.conversationId, clientMessageId, text);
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
        // Drop the unanswered message so the Visitor can edit and resend it.
        setState((s) =>
          s.phase === "ready"
            ? { ...s, messages: s.messages.slice(0, -1), sending: false, error: describe(error) }
            : s,
        );
        throw error;
      }
    }
  }, []);

  return { state, send, restart: () => start(true) };
}
