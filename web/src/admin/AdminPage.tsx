import { useCallback, useEffect, useState } from "react";
import { Link, NavLink, Route, Routes, useNavigate } from "react-router";

import { orgApi, releaseApi } from "../api/org";
import { completeSignIn, signedInUser, signIn, signOut } from "../auth/staff";
import { AgentPage } from "./Agent";
import { NewAgentPage } from "./Studio";
import { ConversationDetailPage, ConversationList } from "./Conversations";
import { EscalationsPage } from "./Escalations";
import { KnowledgeList, KnowledgeSourcePage } from "./Knowledge";
import { SettingsPage } from "./Settings";
import { LeadDetailPage, LeadList } from "./Leads";
import { type AdminSession, AdminSessionContext, useAdminSession } from "./session";
import { Centered, Loading, Row, Section, failure, ms, useLoad } from "./ui";

type GateState =
  | { phase: "loading" }
  | { phase: "signed-out" }
  | { phase: "failed"; message: string }
  | { phase: "ready"; session: AdminSession };

const KIND_LABEL = { admin: "Admin", analyst: "Analyst", service: "Service Identity" } as const;

export function AdminPage() {
  const [state, setState] = useState<GateState>({ phase: "loading" });

  useEffect(() => {
    let live = true;
    void (async () => {
      try {
        const user = await signedInUser();
        if (!user) {
          if (live) setState({ phase: "signed-out" });
          return;
        }
        const me = await orgApi.me(user.access_token);
        if (live) setState({ phase: "ready", session: { token: user.access_token, me } });
      } catch (error) {
        if (live) setState({ phase: "failed", message: failure(error) });
      }
    })();
    return () => {
      live = false;
    };
  }, []);

  if (state.phase === "loading") return <Centered>Loading…</Centered>;
  if (state.phase === "signed-out") {
    return (
      <Centered>
        <h1 className="text-xl font-semibold text-slate-900">Founding Harness admin</h1>
        <p className="mt-2">Admins and Analysts sign in with their Org account.</p>
        <button
          type="button"
          onClick={() => void signIn()}
          className="mt-6 rounded-md bg-indigo-600 px-4 py-2 font-medium text-white hover:bg-indigo-500"
        >
          Sign in
        </button>
      </Centered>
    );
  }
  if (state.phase === "failed") {
    return (
      <Centered>
        <p role="alert" className="text-red-700">
          {state.message}
        </p>
        <button type="button" onClick={() => void signOut()} className="mt-4 text-indigo-600 underline">
          Sign out
        </button>
      </Centered>
    );
  }
  return (
    <AdminSessionContext.Provider value={state.session}>
      <AdminShell />
    </AdminSessionContext.Provider>
  );
}

const NAV = [
  { to: "/admin", label: "Overview", end: true },
  { to: "/admin/conversations", label: "Conversations", end: false },
  { to: "/admin/leads", label: "Leads", end: false },
  { to: "/admin/escalations", label: "Escalations", end: false },
  { to: "/admin/knowledge", label: "Knowledge", end: false },
  { to: "/admin/settings", label: "Settings", end: false },
];

function AdminShell() {
  const { me } = useAdminSession();
  return (
    <div className="min-h-dvh bg-slate-50 text-slate-900">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white px-6 py-3">
        <h1 className="font-semibold">{me.org.name}</h1>
        <nav className="flex gap-1 text-sm">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `rounded-md px-3 py-1.5 ${isActive ? "bg-indigo-50 text-indigo-700" : "text-slate-600 hover:bg-slate-100"}`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="flex items-center gap-3 text-sm">
          <span>{me.name}</span>
          <span className="rounded-full bg-indigo-50 px-2 py-0.5 font-medium text-indigo-700">
            {KIND_LABEL[me.kind]}
          </span>
          <button
            type="button"
            onClick={() => void signOut()}
            className="rounded-md px-3 py-1.5 text-slate-600 hover:bg-slate-100"
          >
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto flex max-w-4xl flex-col gap-6 px-6 py-8">
        <Routes>
          <Route index element={<Overview />} />
          <Route path="agents/new" element={<NewAgentPage />} />
          <Route path="agents/:id" element={<AgentPage />} />
          <Route path="conversations" element={<ConversationList />} />
          <Route path="conversations/:id" element={<ConversationDetailPage />} />
          <Route path="leads" element={<LeadList />} />
          <Route path="leads/:id" element={<LeadDetailPage />} />
          <Route path="escalations" element={<EscalationsPage />} />
          <Route path="knowledge" element={<KnowledgeList />} />
          <Route path="knowledge/:id" element={<KnowledgeSourcePage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<p className="text-slate-600">Page not found.</p>} />
        </Routes>
      </main>
    </div>
  );
}

function Overview() {
  const { token, me } = useAdminSession();
  const load = useCallback(async () => {
    const [agents, sources, leads, escalations] = await Promise.all([
      orgApi.agents(token),
      orgApi.knowledgeSources(token),
      orgApi.leads(token),
      orgApi.escalations(token),
    ]);
    const monitoring = await Promise.all(agents.map((agent) => releaseApi.monitoring(token, agent.id)));
    return [agents, sources, leads, escalations, monitoring] as const;
  }, [token]);
  const { state } = useLoad(load);
  return (
    <Loading state={state}>
      {([agents, sources, leads, escalations, monitoring]) => (
        <>
          <p className="text-sm text-slate-600">
            You can: <span className="font-medium">{me.permissions.join(", ").replaceAll("_", " ")}</span>
          </p>
          <div className="grid grid-cols-2 gap-4">
            <Metric label="Leads" value={leads.length} to="/admin/leads" />
            <Metric
              label="Open escalations"
              value={escalations.filter((escalation) => escalation.status === "open").length}
              to="/admin/escalations"
            />
          </div>
          {me.permissions.includes("edit_agents") && (
            <Link to="agents/new" className="self-start rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500">
              New Agent from a description
            </Link>
          )}
          <Section title="Agents" empty={agents.length === 0}>
            {agents.map((agent, index) => {
              const current = monitoring[index]?.windows[0]?.metrics;
              const p95 = current?.p95_latency_ms;
              return (
                <Row
                  key={agent.id}
                  primary={
                    <Link className="text-indigo-700 underline" to={`agents/${agent.id}`}>
                      {agent.name}
                    </Link>
                  }
                  secondary={agent.slug}
                >
                  {agent.live_version === null ? "not live" : `live: Version ${agent.live_version}`}
                  {current &&
                    ` · ${current.turns} Turns since release · p95 ${ms(p95 ?? null)}`}
                </Row>
              );
            })}
          </Section>
          <Section title="Knowledge Sources" empty={sources.length === 0}>
            {sources.map((source) => (
              <Row
                key={source.id}
                primary={
                  <Link className="text-indigo-700 underline" to={`knowledge/${source.id}`}>
                    {source.name}
                  </Link>
                }
                secondary={source.slug}
              >
                {source.document_count} documents
              </Row>
            ))}
          </Section>
        </>
      )}
    </Loading>
  );
}

function Metric({ label, value, to }: { label: string; value: number; to: string }) {
  return (
    <Link to={to} className="rounded-lg border border-slate-200 bg-white px-4 py-3 hover:border-indigo-300">
      <p className="text-sm text-slate-500">{label}</p>
      <p className="text-2xl font-semibold">{value}</p>
    </Link>
  );
}

export function AdminCallback() {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    completeSignIn()
      .then(() => navigate("/admin", { replace: true }))
      .catch((reason: unknown) => setError(failure(reason)));
  }, [navigate]);

  if (!error) return <Centered>Signing in…</Centered>;
  return (
    <Centered>
      <p role="alert" className="text-red-700">
        {error}
      </p>
      <Link to="/admin" className="mt-4 inline-block text-indigo-600 underline">
        Back to sign-in
      </Link>
    </Centered>
  );
}
