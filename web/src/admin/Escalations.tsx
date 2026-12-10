import { useCallback, useState } from "react";
import { Link } from "react-router";

import { type Escalation, orgApi } from "../api/org";
import { useAdminSession } from "./session";
import { Loading, Row, Section, failure, useLoad, when } from "./ui";

export function EscalationList({ escalations, onChange }: { escalations: Escalation[]; onChange: () => void }) {
  const { token, me } = useAdminSession();
  const [error, setError] = useState<string | null>(null);
  const canResolve = me.permissions.includes("handle_escalations");

  async function resolve(id: string) {
    setError(null);
    try {
      await orgApi.resolveEscalation(token, id);
      onChange();
    } catch (reason) {
      setError(failure(reason));
    }
  }

  return (
    <Section title="Escalations" empty={escalations.length === 0}>
      {error && (
        <li role="alert" className="px-4 py-2 text-sm text-red-700">
          {error}
        </li>
      )}
      {escalations.map((escalation) => (
        <Row
          key={escalation.id}
          primary={escalation.reason}
          secondary={`${escalation.status} · ${when(escalation.created_at)}`}
        >
          <Link className="mr-3 text-indigo-700 underline" to={`/admin/conversations/${escalation.conversation_id}`}>
            conversation
          </Link>
          {escalation.status === "open" && canResolve ? (
            <button
              type="button"
              onClick={() => void resolve(escalation.id)}
              className="rounded-md bg-indigo-600 px-2 py-1 text-white"
            >
              Resolve
            </button>
          ) : (
            escalation.resolved_by && `resolved by ${escalation.resolved_by}`
          )}
        </Row>
      ))}
    </Section>
  );
}

export function EscalationsPage() {
  const { token } = useAdminSession();
  const { state, reload } = useLoad(useCallback(() => orgApi.escalations(token), [token]));
  return <Loading state={state}>{(escalations) => <EscalationList escalations={escalations} onChange={reload} />}</Loading>;
}
