import { useCallback } from "react";
import { Link, useParams } from "react-router";

import { orgApi } from "../api/org";
import { EscalationList } from "./Escalations";
import { useAdminSession } from "./session";
import { Field, label, link, Loading, PageTitle, Row, Section, useLoad, when } from "./ui";

export function ConversationList() {
  const { token } = useAdminSession();
  const { state } = useLoad(useCallback(() => orgApi.conversations(token), [token]));
  return (
    <Loading state={state}>
      {(conversations) => (
        <>
        <PageTitle>Conversations</PageTitle>
        <Section title="Latest 50 live conversations" empty={conversations.length === 0}>
          {conversations.map((conversation) => (
            <Row
              key={conversation.id}
              primary={<Link className={link} to={conversation.id}>{conversation.id.slice(0, 8)}</Link>}
              secondary={`${conversation.channel} · consent ${conversation.consent_status ?? "not asked"}`}
            >
              {when(conversation.created_at)}
            </Row>
          ))}
        </Section>
        </>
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
            <Link to=".." relative="path" className="text-sm text-ink-3 hover:text-ink">
              ← Conversations
            </Link>
            <section className="rise">
              <h2 className="mb-1.5 border-b border-line pb-2 text-[15px] font-semibold tracking-[-0.01em]">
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
                          <Link key={lead.id} className={`${link} mr-2`} to={`/admin/leads/${lead.id}`}>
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
                  <q className="text-ink-3">{item.quote}</q>
                </Row>
              ))}
            </Section>
            <EscalationList escalations={conversation.escalations} onChange={reload} />
            <Section title="Transcript" empty={conversation.messages.length === 0}>
              {conversation.messages.map((message, index) => (
                <li key={index} className="border-b border-line-soft py-3 text-sm last:border-0">
                  <span className="font-medium">{message.role === "user" ? "Visitor" : "Agent"}</span>
                  {message.intent && <span className="ml-2 text-xs text-ink-3">{label(message.intent)}</span>}
                  {message.requests_consent && (
                    <span className="ml-2 rounded-md bg-black/5 px-2 text-xs text-ink-2">asked consent</span>
                  )}
                  <p className="mt-1 whitespace-pre-wrap">{message.content}</p>
                  {message.citations.length > 0 && (
                    <p className="mt-1 text-xs text-ink-3">Sources: {message.citations.join(", ")}</p>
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
