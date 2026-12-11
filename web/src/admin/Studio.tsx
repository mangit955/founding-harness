import { type CSSProperties, type FormEvent, type KeyboardEvent, type ReactNode, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router";

import {
  type AgentConfig,
  type AgentDetail,
  type BuilderMessage,
  type FieldChange,
  type Operation,
  type Proposal,
  releaseApi,
  studioApi,
} from "../api/org";
import type { Consent, ConsentChoice, Message } from "../api/public";
import { ConsentCard } from "../chat/ConsentCard";
import { CONSENT_GIVEN_MESSAGE, userMessage } from "../chat/useChat";
import { GlassButton, GlassSurface } from "../design/Glass";
import { Reveal, useArrivalIndex } from "../design/Reveal";
import { ArrowUp, Check, Plus } from "../design/icons";
import { asText, lineDiff } from "./diff";
import { useAdminSession } from "./session";
import { ErrorLine, failure, ms, useAction } from "./ui";

const MAX_BUILDER_HISTORY = 12;

const EXAMPLE_DESCRIPTION =
  "Create a support agent that answers product questions and qualifies visitors who request a demo.";

export function Panel({
  title,
  aside,
  footer,
  children,
  className = "",
}: {
  title: string;
  aside?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`relative flex min-h-0 flex-col overflow-hidden rounded-2xl bg-panel shadow-[inset_0_0_0_0.5px_rgb(255_255_255/0.08)] ${className}`}
    >
      <header className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-white/[0.06] px-[18px] text-[13px] font-semibold text-snow">
        {title}
        <span className="flex items-center gap-2 text-[12.5px] font-normal text-fog">{aside}</span>
      </header>
      <div className={`min-h-0 flex-1 overflow-y-auto p-[18px] ${footer ? "pb-24" : ""}`}>{children}</div>
      {footer && <div className="absolute inset-x-3 bottom-3 z-10">{footer}</div>}
    </section>
  );
}

function Composer({
  value,
  onChange,
  onSubmit,
  placeholder,
  label,
  busy,
}: {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  placeholder: string;
  label: string;
  busy: boolean;
}) {
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSubmit();
  };
  const key = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) submit(event);
  };
  return (
    <form onSubmit={submit}>
      <GlassSurface glass={{ bend: 34, blur: 7, rim: 22 }} className="flex min-h-14 items-end gap-2 rounded-[28px] py-2 pr-2 pl-5">
        <textarea
          aria-label={label}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={key}
          rows={1}
          placeholder={placeholder}
          className="max-h-36 min-h-10 flex-1 resize-none bg-transparent py-2.5 text-sm text-snow outline-none placeholder:text-fog"
        />
        <GlassButton type="submit" tone="t3" aria-label="Send" disabled={busy || !value.trim()} className="size-10 !px-0">
          <ArrowUp width={15} height={15} />
        </GlassButton>
      </GlassSurface>
    </form>
  );
}

const userBubble = "ml-9 rounded-[18px_18px_6px_18px] bg-raised px-3.5 py-[11px] text-sm leading-normal whitespace-pre-wrap text-[#e5e5e5]";

export type Builder = {
  history: BuilderMessage[];
  proposal: Proposal | null;
  text: string;
  setText: (text: string) => void;
  ask: () => void;
  apply: () => void;
  discard: () => void;
  busy: boolean;
  error: string | null;
};

export function useBuilder(agent: AgentDetail | null, onApplied: () => void): Builder {
  const { token } = useAdminSession();
  const navigate = useNavigate();
  const [history, setHistory] = useState<BuilderMessage[]>([]);
  const [text, setText] = useState(agent ? "" : EXAMPLE_DESCRIPTION);
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const { error, busy, run } = useAction(() => undefined);

  const ask = () => {
    const message = text.trim();
    if (!message || busy) return;
    setText("");
    setHistory((current) => [...current, { role: "admin", content: message }]);
    void run(async () => {
      const recent = history.slice(-MAX_BUILDER_HISTORY);
      try {
        const next = agent
          ? await studioApi.propose(token, agent.id, message, recent)
          : await studioApi.proposeAgent(token, message, recent, proposal?.operations ?? []);
        setHistory((current) => [...current, { role: "builder", content: next.reply }]);
        setProposal(next);
      } catch (reason) {
        setHistory((current) => current.slice(0, -1));
        setText(message);
        throw reason;
      }
    });
  };

  const apply = () => {
    const current = proposal;
    if (!current) return;
    void run(async () => {
      if (agent) {
        await studioApi.apply(token, agent.id, current.base_revision ?? agent.draft_revision, current.operations);
        setProposal(null);
        onApplied();
        return;
      }
      const created = await studioApi.createAgent(token, current.operations);
      navigate(`/admin/agents/${created.id}`);
    });
  };

  return { history, proposal, text, setText, ask, apply, discard: () => setProposal(null), busy, error };
}

const opTarget = (operation: Operation) => {
  const { op, ...rest } = operation;
  const target = Object.values(rest).find((value) => typeof value === "string" && value.length < 48);
  return { op, target: typeof target === "string" ? target : null };
};

export function BuilderColumn({ builder, creating }: { builder: Builder; creating: boolean }) {
  const lastReply = builder.history.reduce((last, message, index) => (message.role === "builder" ? index : last), -1);
  return (
    <Panel
      title="Builder"
      aside="Proposes typed operations"
      footer={
        <Composer
          label={creating ? "Describe the Agent you want" : "Tell the builder what to change"}
          placeholder={creating ? "Describe the Agent you want" : "Describe a change"}
          value={builder.text}
          onChange={builder.setText}
          onSubmit={builder.ask}
          busy={builder.busy}
        />
      }
    >
      <div className="flex flex-col gap-3.5">
        {builder.history.length === 0 && (
          <p className="text-sm leading-relaxed text-fog">
            {creating
              ? "Describe the Agent. The builder proposes a Draft from the Catalog; nothing is created until you confirm."
              : "Ask for a change in plain words. The builder proposes typed operations that you review before they touch the Draft."}
          </p>
        )}
        {builder.history.map((message, index) =>
          message.role === "admin" ? (
            <div key={index} className={`rise ${userBubble}`}>
              {message.content}
            </div>
          ) : (
            <div key={index} className="rise text-sm leading-relaxed whitespace-pre-wrap text-mist">
              <Reveal text={message.content} animate={index === lastReply} />
            </div>
          ),
        )}
        {builder.busy && (
          <p className="font-mono text-[12.5px] text-fog">
            <span className="shimmer">Proposing operations…</span>
          </p>
        )}
        {builder.proposal && (
          <div className="rise flex flex-col gap-2">
            <p className="flex items-center gap-2 font-mono text-[12.5px] text-fog">
              <span className="grid size-3.5 place-items-center rounded-full bg-[#262626] text-[#e5e5e5]">
                <Check width={8} height={8} />
              </span>
              Proposed {builder.proposal.operations.length} {builder.proposal.operations.length === 1 ? "operation" : "operations"} ·{" "}
              {ms(builder.proposal.latency_ms)}
            </p>
            {builder.proposal.operations.map((operation, index) => {
              const { op, target } = opTarget(operation);
              return (
                <div
                  key={index}
                  className="rise flex h-11 items-center gap-2.5 rounded-xl bg-white/[0.03] px-3 text-[13px] text-[#e5e5e5] shadow-[inset_0_0_0_0.5px_rgb(255_255_255/0.08)]"
                  style={{ "--i": index } as CSSProperties}
                >
                  <span className="rounded-md bg-white/[0.08] px-[7px] py-0.5 font-mono text-[11px] text-mist">{op}</span>
                  <span className="truncate">{target}</span>
                </div>
              );
            })}
          </div>
        )}
        <ErrorLine error={builder.error} />
      </div>
    </Panel>
  );
}

function FieldDiff({ change }: { change: FieldChange }) {
  const lines = useMemo(() => lineDiff(asText(change.before), asText(change.after)), [change]);
  const added = lines.filter((line) => line.kind === "add").length;
  const removed = lines.filter((line) => line.kind === "del").length;
  let before = 0;
  return (
    <div className="mb-3 overflow-hidden rounded-xl bg-white/[0.02] shadow-[inset_0_0_0_0.5px_rgb(255_255_255/0.08)]">
      <div className="flex h-10 items-center justify-between border-b border-white/5 px-3.5 text-[12.5px] text-fog">
        <b className="font-medium text-[#e5e5e5]">{change.field}</b>
        <span className="font-mono">
          +{added} −{removed}
        </span>
      </div>
      <div className="overflow-x-auto py-1.5 font-mono text-[12.5px] leading-7">
        {lines.map((line, index) => {
          if (line.kind !== "add") before++;
          return (
            <div
              key={index}
              className={`rise px-3.5 whitespace-pre ${
                line.kind === "add"
                  ? "bg-mint/8 text-mint-text shadow-[inset_2px_0_0_var(--color-mint)]"
                  : line.kind === "del"
                    ? "bg-rose/8 text-rose-text line-through decoration-rose/40 shadow-[inset_2px_0_0_var(--color-rose)]"
                    : "text-fog"
              }`}
              style={{ "--i": Math.min(index, 12) * 0.6 } as CSSProperties}
            >
              <span className="inline-block w-7 text-fog-3 no-underline">{line.kind === "add" ? "+" : before}</span>
              {line.text || " "}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function ProposalDiff({ builder, creating }: { builder: Builder; creating: boolean }) {
  const proposal = builder.proposal;
  if (!proposal) return null;
  return (
    <div className="mb-5">
      {proposal.changes.length === 0 ? (
        <p className="mb-3 text-sm text-fog">No changes proposed.</p>
      ) : (
        proposal.changes.map((change) => <FieldDiff key={change.field} change={change} />)
      )}
      <div className="flex gap-2">
        <GlassButton tone="t3" disabled={builder.busy || proposal.operations.length === 0} onClick={builder.apply}>
          {creating ? "Create Draft Agent" : "Apply to Draft"}
        </GlassButton>
        <GlassButton disabled={builder.busy} onClick={builder.discard}>
          Discard
        </GlassButton>
      </div>
    </div>
  );
}

const pretty = (config: AgentConfig) => JSON.stringify(config, null, 2);

export function JsonEditor({ agent, onSaved, readOnly }: { agent: AgentDetail; onSaved: () => void; readOnly: boolean }) {
  const { token } = useAdminSession();
  const [text, setText] = useState(pretty(agent.draft_config));
  const { error, busy, run } = useAction(onSaved);
  const [parseError, setParseError] = useState<string | null>(null);

  const { draft_config: draft, draft_revision: revision } = agent;
  const saved = useMemo(() => pretty(draft), [revision]);
  useEffect(() => {
    setText(saved);
    setParseError(null);
  }, [saved]);

  const save = () => {
    let config: AgentConfig;
    try {
      config = JSON.parse(text) as AgentConfig;
    } catch (reason) {
      setParseError(reason instanceof Error ? reason.message : "Not valid JSON.");
      return;
    }
    setParseError(null);
    void run(() => releaseApi.saveDraft(token, agent.id, revision, config));
  };

  return (
    <Panel
      title="Draft JSON"
      aside={
        readOnly ? (
          <span>Read only</span>
        ) : (
          <GlassButton disabled={busy || text === saved} onClick={save} className="h-8 px-3 text-[12.5px]">
            Save Draft
          </GlassButton>
        )
      }
      className="h-full"
    >
      <div className="flex h-full flex-col gap-3">
        <ErrorLine error={parseError ?? error} />
        <textarea
          aria-label="Draft JSON"
          value={text}
          onChange={(event) => setText(event.target.value)}
          readOnly={readOnly}
          spellCheck={false}
          className="min-h-[60vh] w-full flex-1 resize-none rounded-xl bg-white/[0.02] p-4 font-mono text-[12.5px] leading-6 text-mist shadow-[inset_0_0_0_0.5px_rgb(255_255_255/0.08)] outline-none focus:shadow-[inset_0_0_0_1px_var(--color-t3)]"
        />
        <p className="text-xs text-fog-2">The server validates the JSON against the Catalog before it saves.</p>
      </div>
    </Panel>
  );
}

const PLAYGROUND_CONSENT =
  "Playground: share a test email to try the consent step. The Lead stays in this Sandbox and never reaches live Leads.";

const newId = () => crypto.randomUUID();

export function Playground({ agent }: { agent: AgentDetail }) {
  const { token } = useAdminSession();
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [consent, setConsent] = useState<Consent>({ status: null, text: PLAYGROUND_CONSENT });
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const restart = () => {
    setConversationId(null);
    setMessages([]);
    setConsent({ status: null, text: PLAYGROUND_CONSENT });
    setError(null);
  };

  const send = async (content: string) => {
    setSending(true);
    setError(null);
    setMessages((current) => [...current, userMessage(content)]);
    try {
      const id = conversationId ?? (await studioApi.startPlayground(token, agent.id)).id;
      setConversationId(id);
      const turn = await studioApi.sendPlayground(token, agent.id, id, newId(), content);
      setMessages((current) => [...current, turn.reply]);
    } catch (reason) {
      setError(failure(reason));
    } finally {
      setSending(false);
    }
  };

  const submit = () => {
    const content = text.trim();
    if (!content || sending) return;
    setText("");
    void send(content);
  };

  const decide = async (choice: ConsentChoice) => {
    if (!conversationId) return;
    setConsent(await studioApi.decidePlaygroundConsent(token, agent.id, conversationId, choice));
    if (choice.decision === "given") await send(CONSENT_GIVEN_MESSAGE);
  };

  const fresh = useArrivalIndex(messages.length);
  const askedAt = messages.reduce((last, message, index) => (message.requests_consent ? index : last), -1);

  return (
    <Panel
      title="Playground"
      aside={
        <>
          <span className="font-mono">Draft r{agent.draft_revision}</span>
          <GlassButton aria-label="New chat" title="New chat" disabled={sending} onClick={restart} className="size-8 !px-0">
            <Plus width={14} height={14} />
          </GlassButton>
        </>
      }
      footer={
        <Composer
          label="Playground message"
          placeholder={`Try a question on Draft r${agent.draft_revision}`}
          value={text}
          onChange={setText}
          onSubmit={submit}
          busy={sending}
        />
      }
    >
      <div className="flex flex-col gap-2">
        {messages.length === 0 && (
          <p className="text-sm leading-relaxed text-fog">
            Chats with the Draft in a Sandbox. Its Turns, Leads and Escalations stay out of live lists and monitoring.
          </p>
        )}
        {messages.map((message, index) => (
          <div key={index} className="rise">
            {message.role === "user" ? (
              <div className={`${userBubble} mb-1`}>{message.content}</div>
            ) : (
              <div className="mb-3 px-0.5 text-[13.5px] leading-[1.58] whitespace-pre-wrap text-mist">
                <Reveal text={message.content} animate={index === fresh} />
                {message.citations.length > 0 && (
                  <span className="mt-2 flex flex-wrap gap-1.5">
                    {message.citations.map((citation, number) => (
                      <span
                        key={citation.ref}
                        title={citation.ref}
                        className="inline-flex h-6 items-center gap-1.5 rounded-[7px] bg-white/[0.04] pr-2.5 pl-1 text-[11.5px] text-fog shadow-[inset_0_0_0_0.5px_rgb(255_255_255/0.08)]"
                      >
                        <i className="grid size-4 place-items-center rounded-[5px] bg-[#262626] text-[10px] text-[#e5e5e5] not-italic">
                          {number + 1}
                        </i>
                        {citation.title}
                        {citation.heading && ` › ${citation.heading}`}
                      </span>
                    ))}
                  </span>
                )}
              </div>
            )}
            {index === askedAt && <ConsentCard consent={consent} disabled={sending} onDecide={decide} />}
          </div>
        ))}
        {sending && (
          <p className="font-mono text-[12.5px] text-fog">
            <span className="shimmer">Running a Turn on the Draft…</span>
          </p>
        )}
        <ErrorLine error={error} />
      </div>
    </Panel>
  );
}
