import { type FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router";

import {
  type AgentConfig,
  type AgentDetail,
  type BuilderMessage,
  type FieldChange,
  type Proposal,
  releaseApi,
  studioApi,
} from "../api/org";
import type { Consent, ConsentChoice, Message } from "../api/public";
import { ConsentCard } from "../chat/ConsentCard";
import { useAdminSession } from "./session";
import { ErrorLine, failure, ms, primary, secondary, useAction } from "./ui";

const MAX_BUILDER_HISTORY = 12;

export const EXAMPLE_DESCRIPTION =
  "Create a support agent that answers product questions and qualifies visitors who request a demo.";

const shown = (value: unknown) =>
  typeof value === "string" ? value : value === null || value === undefined ? "–" : JSON.stringify(value);

function ChangeTable({ changes }: { changes: FieldChange[] }) {
  if (changes.length === 0) return <p className="text-sm text-slate-500">No changes proposed.</p>;
  return (
    <table className="w-full table-fixed text-left text-xs">
      <thead className="text-slate-500">
        <tr>
          <th className="w-1/5 px-2 py-1 font-medium">Field</th>
          <th className="px-2 py-1 font-medium">Before</th>
          <th className="px-2 py-1 font-medium">After</th>
        </tr>
      </thead>
      <tbody>
        {changes.map((change) => (
          <tr key={change.field} className="border-t border-slate-100 align-top">
            <td className="px-2 py-1 font-mono">{change.field}</td>
            <td className="whitespace-pre-wrap break-words px-2 py-1 text-red-800 line-through decoration-red-300">
              {shown(change.before)}
            </td>
            <td className="whitespace-pre-wrap break-words px-2 py-1 text-emerald-800">{shown(change.after)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

type BuilderProps = { agent: AgentDetail | null; onApplied: () => void };

export function BuilderChat({ agent, onApplied }: BuilderProps) {
  const { token } = useAdminSession();
  const navigate = useNavigate();
  const [history, setHistory] = useState<BuilderMessage[]>([]);
  const [text, setText] = useState(agent ? "" : EXAMPLE_DESCRIPTION);
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const { error, busy, run } = useAction(() => undefined);

  const ask = (event: FormEvent) => {
    event.preventDefault();
    const message = text.trim();
    if (!message) return;
    void run(async () => {
      const recent = history.slice(-MAX_BUILDER_HISTORY);
      const next = agent
        ? await studioApi.propose(token, agent.id, message, recent)
        : await studioApi.proposeAgent(token, message, recent, proposal?.operations ?? []);
      setHistory([...history, { role: "admin", content: message }, { role: "builder", content: next.reply }]);
      setProposal(next);
      setText("");
    });
  };

  const apply = (current: Proposal) =>
    run(async () => {
      if (agent) {
        await studioApi.apply(token, agent.id, current.base_revision ?? agent.draft_revision, current.operations);
        setProposal(null);
        onApplied();
        return;
      }
      const created = await studioApi.createAgent(token, current.operations);
      navigate(`/admin/agents/${created.id}`);
    });

  return (
    <div className="flex flex-col gap-3">
      <ErrorLine error={error} />
      {history.length > 0 && (
        <ol className="flex flex-col gap-2 text-sm">
          {history.map((message, index) => (
            <li
              key={index}
              className={`max-w-prose rounded-lg px-3 py-2 ${
                message.role === "admin" ? "self-end bg-indigo-600 text-white" : "self-start bg-slate-100"
              }`}
            >
              {message.content}
            </li>
          ))}
        </ol>
      )}
      {proposal && (
        <div className="rounded-md border border-indigo-200">
          <p className="border-b border-indigo-100 bg-indigo-50 px-3 py-2 text-xs text-slate-600">
            Proposed change · {proposal.operations.length} operations · {proposal.model_calls} model calls ·{" "}
            {ms(proposal.latency_ms)}
          </p>
          <div className="p-2">
            <ChangeTable changes={proposal.changes} />
          </div>
          <div className="flex gap-2 border-t border-indigo-100 px-3 py-2">
            <button
              type="button"
              className={primary}
              disabled={busy || proposal.operations.length === 0}
              onClick={() => void apply(proposal)}
            >
              {agent ? "Apply to Draft" : "Create Draft Agent"}
            </button>
            <button type="button" className={secondary} disabled={busy} onClick={() => setProposal(null)}>
              Discard
            </button>
          </div>
        </div>
      )}
      <form onSubmit={ask} className="flex flex-col gap-2">
        <label htmlFor="builder-message" className="text-sm text-slate-600">
          {agent ? "Tell the builder what to change" : "Describe the Agent you want"}
        </label>
        <textarea
          id="builder-message"
          value={text}
          onChange={(event) => setText(event.target.value)}
          rows={3}
          className="w-full rounded-md border border-slate-300 p-2 text-sm"
        />
        <div>
          <button type="submit" className={primary} disabled={busy || !text.trim()}>
            {busy ? "Thinking…" : "Propose"}
          </button>
        </div>
      </form>
    </div>
  );
}

const pretty = (config: AgentConfig) => JSON.stringify(config, null, 2);

export function JsonEditor({ agent, onSaved }: { agent: AgentDetail; onSaved: () => void }) {
  const { token } = useAdminSession();
  const [text, setText] = useState(pretty(agent.draft_config));
  const { error, busy, run } = useAction(onSaved);
  const [parseError, setParseError] = useState<string | null>(null);

  const { draft_config: draft, draft_revision: revision } = agent;
  useEffect(() => {
    setText(pretty(draft));
    setParseError(null);
  }, [revision]);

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
    <div className="flex flex-col gap-2">
      <ErrorLine error={parseError ?? error} />
      <textarea
        aria-label="Draft JSON"
        value={text}
        onChange={(event) => setText(event.target.value)}
        rows={22}
        spellCheck={false}
        className="w-full rounded-md border border-slate-300 p-2 font-mono text-xs"
      />
      <p className="text-xs text-slate-500">The server validates the JSON against the Catalog before it saves.</p>
      <div>
        <button type="button" className={secondary} disabled={busy || text === pretty(draft)} onClick={save}>
          Save Draft
        </button>
      </div>
    </div>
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
    setMessages((current) => [
      ...current,
      { role: "user", content, citations: [], intent: null, grounding: null, requests_consent: false },
    ]);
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

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const content = text.trim();
    if (!content) return;
    setText("");
    void send(content);
  };

  const decide = async (choice: ConsentChoice) => {
    if (!conversationId) return;
    setConsent(await studioApi.decidePlaygroundConsent(token, agent.id, conversationId, choice));
    if (choice.decision === "given") await send("I've shared my email and agreed to be contacted.");
  };

  const asked = messages.some((message) => message.requests_consent);

  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-slate-500">
        Chats with Draft revision {agent.draft_revision} in a Sandbox. Its Turns, Leads and Escalations stay out of
        live lists and monitoring.
      </p>
      <ErrorLine error={error} />
      <ol className="flex min-h-24 flex-col gap-2 text-sm">
        {messages.map((message, index) => (
          <li
            key={index}
            className={`max-w-prose whitespace-pre-wrap rounded-lg px-3 py-2 ${
              message.role === "user" ? "self-end bg-indigo-600 text-white" : "self-start bg-slate-100"
            }`}
          >
            {message.content}
            {message.citations.length > 0 && (
              <span className="mt-1 block text-xs text-slate-500">
                Sources: {message.citations.map((citation) => citation.title).join(", ")}
              </span>
            )}
          </li>
        ))}
      </ol>
      {asked && <ConsentCard consent={consent} disabled={sending} onDecide={decide} />}
      <form onSubmit={submit} className="flex gap-2">
        <input
          aria-label="Playground message"
          value={text}
          onChange={(event) => setText(event.target.value)}
          disabled={sending}
          placeholder="Message the Draft…"
          className="min-w-0 flex-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm"
        />
        <button type="submit" className={primary} disabled={sending || !text.trim()}>
          Send
        </button>
        <button type="button" className={secondary} disabled={sending} onClick={restart}>
          New chat
        </button>
      </form>
    </div>
  );
}

export function NewAgentPage() {
  return (
    <section className="rounded-lg border border-slate-200 bg-white">
      <h2 className="border-b border-slate-200 px-4 py-2 text-sm font-semibold">New Agent</h2>
      <div className="p-4">
        <p className="mb-3 text-sm text-slate-600">
          The builder proposes a Draft from the Catalog. Nothing is created until you click Create Draft Agent.
        </p>
        <BuilderChat agent={null} onApplied={() => undefined} />
      </div>
    </section>
  );
}
