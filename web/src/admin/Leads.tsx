import { useCallback } from "react";
import { Link, useParams } from "react-router";

import { orgApi } from "../api/org";
import { useAdminSession } from "./session";
import { Field, label, link, Loading, PageTitle, Row, Section, useLoad, when } from "./ui";

export function LeadList() {
  const { token } = useAdminSession();
  const { state } = useLoad(useCallback(() => orgApi.leads(token), [token]));
  return (
    <Loading state={state}>
      {(leads) => (
        <>
        <PageTitle>Leads</PageTitle>
        <Section title="Latest 100 with consent" empty={leads.length === 0}>
          {leads.map((lead) => (
            <Row
              key={lead.id}
              primary={<Link className={link} to={lead.id}>{lead.email}</Link>}
              secondary={[lead.name, lead.company].filter(Boolean).join(" · ")}
            >
              {label(lead.next_action) ?? "summary pending"}
              {lead.commercial_intent && ` · ${lead.commercial_intent} intent`}
            </Row>
          ))}
        </Section>
        </>
      )}
    </Loading>
  );
}

export function LeadDetailPage() {
  const { token } = useAdminSession();
  const { id = "" } = useParams();
  const { state } = useLoad(useCallback(() => orgApi.lead(token, id), [token, id]));
  return (
    <Loading state={state}>
      {(lead) => (
        <div className="flex flex-col gap-6">
          <Link to=".." relative="path" className="text-sm text-ink-3 hover:text-ink">
            ← Leads
          </Link>
          <section className="rise">
            <h2 className="mb-1.5 border-b border-line pb-2 text-[15px] font-semibold tracking-[-0.01em]">{lead.email}</h2>
            <dl>
              <Field label="Name" value={lead.name} />
              <Field label="Email" value={lead.email} />
              <Field label="Company" value={lead.company} />
              <Field label="Designation" value={lead.designation} />
              <Field label="Industry" value={lead.industry} />
              <Field label="Product interest" value={lead.product_interest} />
              <Field label="Business problem" value={lead.business_problem} />
              <Field label="Existing systems" value={lead.existing_systems} />
              <Field label="Timeline" value={lead.timeline} />
              <Field label="Commercial intent" value={lead.commercial_intent} />
              <Field label="Consent" value={`${when(lead.consent_at)}: “${lead.consent_text}”`} />
              <Field label="Summary" value={lead.summary ?? (lead.summarized_revision === null ? "pending" : null)} />
              <Field label="Next action" value={label(lead.next_action)} />
              <Field label="Next action note" value={lead.next_action_note} />
              <Field
                label="Conversation"
                value={
                  lead.conversation_id && (
                    <Link className={link} to={`/admin/conversations/${lead.conversation_id}`}>
                      {lead.conversation_id.slice(0, 8)}
                    </Link>
                  )
                }
              />
              <Field label="Updated" value={`${when(lead.updated_at)} (revision ${lead.revision})`} />
            </dl>
          </section>
        </div>
      )}
    </Loading>
  );
}
