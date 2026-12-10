import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import { useParams } from "react-router";

import type { Consent, ConsentChoice, Message } from "../api/public";
import { ConsentCard } from "./ConsentCard";
import { useChat } from "./useChat";

export function ChatPage() {
  const { org = "", agent = "" } = useParams();
  const { state, send, decideConsent, restart } = useChat(org, agent);

  return (
    <div className="flex h-dvh flex-col bg-slate-50 text-slate-900">
      <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3">
        <h1 className="font-semibold">{state.phase === "ready" ? state.agentName : "Assistant"}</h1>
        {state.phase !== "starting" && (
          <button
            type="button"
            onClick={() => void restart()}
            className="rounded-md px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100"
          >
            New conversation
          </button>
        )}
      </header>

      {state.phase === "starting" && <p className="m-auto text-slate-500">Connecting…</p>}
      {state.phase === "unavailable" && <p className="m-auto px-4 text-slate-600">{state.reason}</p>}
      {state.phase === "ready" && (
        <>
          <MessageList
            messages={state.messages}
            sending={state.sending}
            consent={state.consent}
            onDecide={decideConsent}
          />
          {state.error && (
            <p role="alert" className="mx-auto w-full max-w-2xl px-4 pb-2 text-sm text-red-700">
              {state.error}
            </p>
          )}
          <Composer disabled={state.sending} onSend={send} />
        </>
      )}
    </div>
  );
}

type MessageListProps = {
  messages: Message[];
  sending: boolean;
  consent: Consent;
  onDecide: (choice: ConsentChoice) => Promise<void>;
};

function MessageList({ messages, sending, consent, onDecide }: MessageListProps) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages.length, sending, consent.status]);
  const consentAskedAt = messages.reduce((last, message, index) => (message.requests_consent ? index : last), -1);

  return (
    <div className="flex-1 overflow-y-auto" aria-live="polite">
      <div className="mx-auto flex max-w-2xl flex-col gap-4 px-4 py-6">
        {messages.length === 0 && (
          <p className="text-center text-slate-500">Ask a question to get started.</p>
        )}
        {messages.map((message, index) => (
          <div key={index} className="flex flex-col gap-2">
            <MessageBubble message={message} />
            {index === consentAskedAt && (
              <ConsentCard consent={consent} disabled={sending} onDecide={onDecide} />
            )}
          </div>
        ))}
        {sending && <p className="text-sm text-slate-500">Thinking…</p>}
        <div ref={end} />
      </div>
    </div>
  );
}

function MessageBubble({ message }: { message: Message }) {
  const mine = message.role === "user";
  return (
    <div className={mine ? "self-end" : "self-start"}>
      <div
        className={`max-w-prose rounded-2xl px-4 py-2.5 whitespace-pre-wrap ${
          mine ? "bg-indigo-600 text-white" : "border border-slate-200 bg-white"
        }`}
      >
        {message.content}
      </div>
      {message.citations.length > 0 && (
        <ul className="mt-1.5 flex flex-wrap gap-1.5" aria-label="Sources">
          {message.citations.map((citation) => (
            <li
              key={citation.ref}
              title={citation.ref}
              className="rounded-full bg-slate-200 px-2.5 py-0.5 text-xs text-slate-700"
            >
              {citation.title}
              {citation.heading && ` › ${citation.heading}`}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Composer({ disabled, onSend }: { disabled: boolean; onSend: (text: string) => Promise<void> }) {
  const [text, setText] = useState("");

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    setText("");
    try {
      await onSend(trimmed);
    } catch {
      setText(trimmed);
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) void submit(event);
  }

  return (
    <form onSubmit={submit} className="border-t border-slate-200 bg-white">
      <div className="mx-auto flex max-w-2xl items-end gap-2 px-4 py-3">
        <textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          rows={1}
          placeholder="Type your message"
          aria-label="Message"
          className="max-h-40 flex-1 resize-none rounded-lg border border-slate-300 px-3 py-2 focus:border-indigo-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={disabled || !text.trim()}
          className="rounded-lg bg-indigo-600 px-4 py-2 font-medium text-white disabled:opacity-40"
        >
          Send
        </button>
      </div>
    </form>
  );
}
