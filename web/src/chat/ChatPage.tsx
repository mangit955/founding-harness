import { type CSSProperties, type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import { useParams } from "react-router";

import type { Citation, Consent, ConsentChoice, Message } from "../api/public";
import { GlassButton, GlassSurface } from "../design/Glass";
import { Reveal, useArrivalIndex } from "../design/Reveal";
import { usePrefersReducedMotion } from "../design/motion";
import { ArrowUp, Check, Mark, Plus } from "../design/icons";
import { ConsentCard } from "./ConsentCard";
import { useChat } from "./useChat";

export function ChatPage() {
  const { org = "", agent = "" } = useParams();
  const { state, send, decideConsent, restart } = useChat(org, agent);

  return (
    <div className="relative h-dvh overflow-hidden bg-paper text-ink">
      <GlassSurface
        glass={{ bend: 36, blur: 9, rim: 22 }}
        className="fixed top-3.5 left-1/2 z-20 flex h-14 w-[min(760px,calc(100%-24px))] -translate-x-1/2 items-center justify-between rounded-[28px] pr-2 pl-[18px]"
      >
        <div className="flex items-center gap-2.5 text-[15px] font-semibold tracking-[-0.01em]">
          <Mark />
          {state.phase === "ready" ? state.agentName : "Assistant"}
        </div>
        {state.phase !== "starting" && (
          <GlassButton onClick={() => void restart()}>
            <Plus />
            New chat
          </GlassButton>
        )}
      </GlassSurface>

      {state.phase === "starting" && (
        <p className="grid h-full place-items-center text-ink-3">
          <span className="shimmer">Connecting…</span>
        </p>
      )}
      {state.phase === "unavailable" && <p className="grid h-full place-items-center px-4 text-ink-2">{state.reason}</p>}
      {state.phase === "ready" && (
        <>
          <MessageList
            messages={state.messages}
            sending={state.sending}
            consent={state.consent}
            error={state.error}
            onDecide={decideConsent}
          />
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
  error: string | null;
  onDecide: (choice: ConsentChoice) => Promise<void>;
};

function MessageList({ messages, sending, consent, error, onDecide }: MessageListProps) {
  const end = useRef<HTMLDivElement>(null);
  const fresh = useArrivalIndex(messages.length);
  const reduced = usePrefersReducedMotion();

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end", behavior: reduced ? "auto" : "smooth" });
  }, [messages.length, sending, consent.status, reduced]);

  const consentAskedAt = messages.reduce((last, message, index) => (message.requests_consent ? index : last), -1);

  return (
    <div className="h-full overflow-y-auto" aria-live="polite">
      <div className="mx-auto flex w-full max-w-[680px] flex-col px-5 pt-24 pb-36">
        {messages.length === 0 && !sending && (
          <h1 className="display rise mt-16 text-center text-[40px] leading-[1.08] font-semibold">
            How can we help?
            <span className="block text-ink-4">Answers cite our docs.</span>
          </h1>
        )}
        {messages.map((message, index) => (
          <div key={index} className="rise" style={{ "--i": 0 } as CSSProperties}>
            {message.role === "user" ? (
              <UserBubble text={message.content} />
            ) : (
              <Answer message={message} animate={index === fresh} />
            )}
            {index === consentAskedAt && <ConsentCard consent={consent} disabled={sending} onDecide={onDecide} />}
          </div>
        ))}
        {sending && (
          <p className="mb-6 text-[12.5px] text-ink-3">
            <span className="shimmer">Searching knowledge…</span>
          </p>
        )}
        {error && (
          <p role="alert" className="mb-6 text-sm text-alert">
            {error}
          </p>
        )}
        <div ref={end} />
      </div>
    </div>
  );
}

function UserBubble({ text }: { text: string }) {
  return (
    <div className="mb-7 flex justify-end">
      <div className="max-w-[470px] rounded-[22px] bg-bubble px-[18px] py-[11px] text-[15.5px] leading-normal whitespace-pre-wrap">
        {text}
      </div>
    </div>
  );
}

function Answer({ message, animate }: { message: Message; animate: boolean }) {
  return (
    <div className="mb-8">
      {message.citations.length > 0 && (
        <p className="mb-3 flex items-center gap-2 text-[12.5px] text-ink-3">
          <span className="grid size-3.5 place-items-center rounded-full bg-ink text-white">
            <Check width={8} height={8} />
          </span>
          Read {message.citations.length} {message.citations.length === 1 ? "source" : "sources"}
        </p>
      )}
      <div className="text-base leading-[1.68] whitespace-pre-wrap text-[#1d1d21]">
        <Reveal text={message.content} animate={animate} />
      </div>
      {message.citations.length > 0 && <Sources citations={message.citations} />}
    </div>
  );
}

function Sources({ citations }: { citations: Citation[] }) {
  return (
    <ol className="mt-3.5 flex flex-wrap gap-x-[18px] gap-y-2 text-[13px] text-ink-2" aria-label="Sources">
      {citations.map((citation, index) => (
        <li key={citation.ref} title={citation.ref} className="flex items-center gap-1.5">
          <span className="grid size-4 place-items-center rounded-[5px] bg-cite/10 text-[10.5px] font-semibold text-cite">
            {index + 1}
          </span>
          {citation.title}
          {citation.heading && ` › ${citation.heading}`}
        </li>
      ))}
    </ol>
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
    <form onSubmit={submit} className="fixed bottom-6 left-1/2 z-20 w-[min(720px,calc(100%-24px))] -translate-x-1/2">
      <GlassSurface
        glass={{ bend: 40, blur: 6, rim: 24 }}
        className="flex min-h-16 items-end gap-2 rounded-[32px] py-2.5 pr-2.5 pl-6"
      >
        <textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          rows={1}
          placeholder="Ask a question"
          aria-label="Message"
          className="max-h-40 min-h-11 flex-1 resize-none bg-transparent py-2.5 text-base text-ink outline-none placeholder:text-ink-3"
        />
        <GlassButton type="submit" tone="ink" aria-label="Send" disabled={disabled || !text.trim()} className="size-11 !px-0">
          <ArrowUp />
        </GlassButton>
      </GlassSurface>
    </form>
  );
}
