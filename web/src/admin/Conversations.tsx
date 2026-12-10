import { useCallback } from "react";
import { Link, useParams } from "react-router";

import { orgApi } from "../api/org";
import { EscalationList } from "./Escalations";
import { useAdminSession } from "./session";
import { Field, Loading, Row, Section, label, useLoad, when } from "./ui";

export function ConversationList() {
  const { token } = useAdminSession();
  const { state } = useLoad(useCallback(() => orgApi.conversations(token), [token]));
  return (
    <Loading state={state}>
      {(conversations) => (
        <Section title="Conversations" empty={conversations.length === 0}>
          {conversations.map((conversation) => (
            <Row
              key={conversation.id}
              primary={<Link className="text-indigo-700 underline" to={conversation.id}>{conversation.id.slice(0, 8)}</Link>}
              secondary={`${conversation.channel} · consent ${conversation.consent_status ?? "not asked"}`}
            >
              {when(conversation.created_at)}
            </Row>
          ))}
        </Section>
      )}
    </Loading>
  );
}

type Requirement = { value: string; quote: string };

function requirementsOf(state: Record<string, unknown>): [string, Requirement][] {
  const recorded = state.requirements;
  if (typeof recorded !== "object" || recorded === null) return [];
  return Object.entries(recorded).flatMap(([field, item]: [string, unknown]) =>
    typeof item === "object" && item !== null && "value" in item && "quote" in item
      ? [[field, { value: String(item.value), quote: String(item.quote) }] satisfies [string, Requirement]]
      : [],
  );
}

export function ConversationDetailPage() {
  const { token } = useAdminSession();
  const { id = "" } = useParams();
  const { state, reload } = useLoad(useCallback(() => orgApi.conversation(token, id), [token, id]));
  return (
    <Loading state={state}>
      {(conversation) => {
        const requirements = requirementsOf(conversation.state);
        return (
          <div className="flex flex-col gap-6">
            <Link to=".." relative="path" className="text-sm text-indigo-700 underline">
              ← Conversations
            </Link>
            <section className="rounded-lg border border-slate-200 bg-white">
              <h2 className="border-b border-slate-200 px-4 py-2 text-sm font-semibold">
                Conversation {conversation.id.slice(0, 8)}
              </h2>
              <dl>
                <Field label="Started" value={when(conversation.created_at)} />
                <Field label="Consent" value={conversation.consent_status ?? "not asked"} />
                <Field label="Consent given at" value={when(conversation.consent_at)} />
                <Field
                  label="Leads"
                  value={
                    conversation.leads.length === 0
                      ? "none"
                      : conversation.leads.map((lead) => (
                          <Link key={lead.id} className="mr-2 text-indigo-700 underline" to={`/admin/leads/${lead.id}`}>
                            {lead.email}
                          </Link>
                        ))
                  }
                />
              </dl>
            </section>
            <Section title="Stated requirements" empty={requirements.length === 0}>
              {requirements.map(([field, item]) => (
                <Row key={field} primary={label(field)} secondary={item.value}>
                  <q className="text-slate-500">{item.quote}</q>
                </Row>
              ))}
            </Section>
            <EscalationList escalations={conversation.escalations} onChange={reload} />
            <Section title="Transcript" empty={conversation.messages.length === 0}>
              {conversation.messages.map((message, index) => (
                <li key={index} className="border-b border-slate-100 px-4 py-2 text-sm last:border-0">
                  <span className="font-medium">{message.role === "user" ? "Visitor" : "Agent"}</span>
                  {message.intent && <span className="ml-2 text-xs text-slate-500">{label(message.intent)}</span>}
                  {message.requests_consent && (
                    <span className="ml-2 rounded-full bg-indigo-50 px-2 text-xs text-indigo-700">asked consent</span>
                  )}
                  <p className="mt-1 whitespace-pre-wrap">{message.content}</p>
                  {message.citations.length > 0 && (
                    <p className="mt-1 text-xs text-slate-500">Sources: {message.citations.join(", ")}</p>
                  )}
                </li>
              ))}
            </Section>
            <Section title="Turns" empty={conversation.turns.length === 0}>
              {conversation.turns.map((turn) => (
                <Row key={turn.id} primary={turn.status} secondary={turn.model}>
                  {turn.latency_ms ?? "–"} ms · {turn.tool_call_count} tool calls
                  {turn.error_code && ` · ${turn.error_code}`}
                </Row>
              ))}
            </Section>
          </div>
        );
      }}
    </Loading>
  );
}
