import { type ReactNode, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";

import { ApiError } from "../api/http";
import {
  type AgentSummary,
  type ConversationSummary,
  type KnowledgeSourceSummary,
  type Me,
  orgApi,
} from "../api/org";
import { completeSignIn, signedInUser, signIn, signOut } from "../auth/staff";

type Overview = {
  me: Me;
  agents: AgentSummary[];
  sources: KnowledgeSourceSummary[];
  conversations: ConversationSummary[];
};

type AdminState =
  | { phase: "loading" }
  | { phase: "signed-out" }
  | { phase: "failed"; message: string }
  | { phase: "ready"; overview: Overview };

const KIND_LABEL = { admin: "Admin", analyst: "Analyst", service: "Service Identity" } as const;

async function loadOverview(token: string): Promise<Overview> {
  const [me, agents, sources, conversations] = await Promise.all([
    orgApi.me(token),
    orgApi.agents(token),
    orgApi.knowledgeSources(token),
    orgApi.conversations(token),
  ]);
  return { me, agents, sources, conversations };
}

function failure(error: unknown): string {
  if (error instanceof ApiError && error.status === 403) return "Your account has no access to an Org.";
  return error instanceof Error ? error.message : "Something went wrong.";
}

export function AdminPage() {
  const [state, setState] = useState<AdminState>({ phase: "loading" });

  useEffect(() => {
    let live = true;
    void (async () => {
      try {
        const user = await signedInUser();
        if (!user) {
          if (live) setState({ phase: "signed-out" });
          return;
        }
        const overview = await loadOverview(user.access_token);
        if (live) setState({ phase: "ready", overview });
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
  return <OverviewView overview={state.overview} />;
}

function OverviewView({ overview }: { overview: Overview }) {
  const { me, agents, sources, conversations } = overview;
  return (
    <div className="min-h-dvh bg-slate-50 text-slate-900">
      <header className="flex items-center justify-between border-b border-slate-200 bg-white px-6 py-3">
        <h1 className="font-semibold">{me.org.name}</h1>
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
        <p className="text-sm text-slate-600">
          You can: <span className="font-medium">{me.permissions.join(", ").replaceAll("_", " ")}</span>
        </p>
        <Section title="Agents" empty={agents.length === 0}>
          {agents.map((agent) => (
            <Row key={agent.id} primary={agent.name} secondary={agent.slug}>
              {agent.live_version === null ? "not live" : `live: Version ${agent.live_version}`}
            </Row>
          ))}
        </Section>
        <Section title="Knowledge Sources" empty={sources.length === 0}>
          {sources.map((source) => (
            <Row key={source.id} primary={source.name} secondary={source.slug}>
              {source.document_count} documents
            </Row>
          ))}
        </Section>
        <Section title="Recent Conversations" empty={conversations.length === 0}>
          {conversations.map((conversation) => (
            <Row
              key={conversation.id}
              primary={conversation.id.slice(0, 8)}
              secondary={conversation.channel}
            >
              {new Date(conversation.created_at).toLocaleString()}
            </Row>
          ))}
        </Section>
      </main>
    </div>
  );
}

function Section({ title, empty, children }: { title: string; empty: boolean; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white">
      <h2 className="border-b border-slate-200 px-4 py-2 text-sm font-semibold">{title}</h2>
      {empty ? <p className="px-4 py-3 text-sm text-slate-500">None yet.</p> : <ul>{children}</ul>}
    </section>
  );
}

function Row({ primary, secondary, children }: { primary: string; secondary: string; children: ReactNode }) {
  return (
    <li className="flex items-center justify-between border-b border-slate-100 px-4 py-2 text-sm last:border-0">
      <span>
        <span className="font-medium">{primary}</span>
        <span className="ml-2 text-slate-500">{secondary}</span>
      </span>
      <span className="text-slate-600">{children}</span>
    </li>
  );
}

function Centered({ children }: { children: ReactNode }) {
  return <main className="mx-auto max-w-md px-4 py-24 text-center text-slate-700">{children}</main>;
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
