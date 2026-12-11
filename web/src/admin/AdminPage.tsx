import { type ReactNode, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, NavLink, Route, Routes, useLocation, useNavigate } from "react-router";

import { orgApi } from "../api/org";
import { completeSignIn, signedInUser, signIn, signOut } from "../auth/staff";
import { Bubble, Doc, Exit, Gear, Grid, Mark, Person, RaiseHand } from "../design/icons";
import { ConversationDetailPage, ConversationList } from "./Conversations";
import { EscalationsPage } from "./Escalations";
import { KnowledgeList, KnowledgeSourcePage } from "./Knowledge";
import { LeadDetailPage, LeadList } from "./Leads";
import { Overview } from "./Overview";
import { type AdminSession, AdminSessionContext, useAdminSession } from "./session";
import { SettingsPage } from "./Settings";
import { NewAgentStudio, StudioPage } from "./StudioPage";
import { Centered, failure, link, primary, useLoad } from "./ui";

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

  if (state.phase === "loading") {
    return (
      <Gate>
        <span className="shimmer">Loading…</span>
      </Gate>
    );
  }
  if (state.phase === "signed-out") {
    return (
      <Gate>
        <span className="mx-auto mb-6 grid size-11 place-items-center rounded-[13px] bg-ink">
          <Mark inverted size={22} />
        </span>
        <h1 className="display text-[28px] font-semibold text-ink">Founding Harness</h1>
        <p className="mt-2 text-ink-2">Admins and Analysts sign in with their Org account.</p>
        <button type="button" onClick={() => void signIn()} className={`${primary} mt-7 h-12 px-6 text-[15px]`}>
          Sign in
        </button>
      </Gate>
    );
  }
  if (state.phase === "failed") {
    return (
      <Gate>
        <p role="alert" className="text-alert">
          {state.message}
        </p>
        <button type="button" onClick={() => void signOut()} className={`${link} mt-4`}>
          Sign out
        </button>
      </Gate>
    );
  }
  return (
    <AdminSessionContext.Provider value={state.session}>
      <Routes>
        <Route path="agents/new" element={<NewAgentStudio />} />
        <Route path="agents/:id" element={<StudioPage />} />
        <Route path="*" element={<AdminShell />} />
      </Routes>
    </AdminSessionContext.Provider>
  );
}

function Gate({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-dvh place-items-center bg-canvas">
      <main className="rise w-full max-w-sm px-4 text-center text-ink-2">{children}</main>
    </div>
  );
}

const NAV = [
  { to: "/admin", label: "Overview", end: true, icon: Grid },
  { to: "/admin/conversations", label: "Conversations", end: false, icon: Bubble },
  { to: "/admin/leads", label: "Leads", end: false, icon: Person },
  { to: "/admin/escalations", label: "Escalations", end: false, icon: RaiseHand },
  { to: "/admin/knowledge", label: "Knowledge", end: false, icon: Doc },
  { to: "/admin/settings", label: "Settings", end: false, icon: Gear },
] as const;

const navItem = ({ isActive }: { isActive: boolean }) =>
  `relative z-10 flex h-9 items-center gap-[11px] rounded-[10px] px-2.5 text-[13.5px] font-medium transition-colors duration-300 ${
    isActive ? "text-ink" : "text-ink-2 hover:text-ink"
  }`;

function AdminShell() {
  const { token, me } = useAdminSession();
  const { pathname } = useLocation();
  const nav = useRef<HTMLElement>(null);
  const [selection, setSelection] = useState<number | null>(null);
  const { state: agents } = useLoad(useCallback(() => orgApi.agents(token), [token]));

  useLayoutEffect(() => {
    const active = nav.current?.querySelector<HTMLElement>("a[aria-current=page]");
    setSelection(active ? active.offsetTop : null);
  }, [pathname, agents.phase]);

  return (
    <div className="grid h-dvh grid-cols-[232px_minmax(0,1fr)] bg-canvas text-ink">
      <aside className="flex min-h-0 flex-col px-3 py-[18px]">
        <div className="flex items-center gap-2.5 px-2.5 pt-1 pb-[22px]">
          <span className="grid size-[26px] place-items-center rounded-lg bg-ink">
            <Mark inverted size={14} />
          </span>
          <span className="min-w-0 text-sm leading-tight font-semibold tracking-[-0.01em]">
            <span className="block truncate">{me.org.name}</span>
            <span className="block text-xs font-medium text-ink-3">Founding Harness</span>
          </span>
        </div>
        <nav ref={nav} className="relative min-h-0 flex-1 overflow-y-auto" aria-label="Admin">
          {selection !== null && (
            <span
              aria-hidden="true"
              className="slide-x absolute inset-x-0 top-0 h-9 rounded-[10px] bg-white shadow-[0_0_0_0.5px_rgb(0_0_0/0.08),0_1px_2px_rgb(0_0_0/0.05),0_4px_10px_-4px_rgb(0_0_0/0.08)]"
              style={{ transform: `translateY(${selection}px)` }}
            />
          )}
          {NAV.slice(0, 5).map(({ to, label, end, icon: Icon }) => (
            <NavLink key={to} to={to} end={end} className={navItem}>
              <Icon className="opacity-75" />
              {label}
            </NavLink>
          ))}
          {agents.phase === "ready" && agents.data.length > 0 && (
            <>
              <p className="px-2.5 pt-[18px] pb-1.5 text-xs font-medium text-ink-3">Agents</p>
              {agents.data.map((agent) => (
                <NavLink key={agent.id} to={`/admin/agents/${agent.id}`} className={navItem}>
                  <span
                    className={`mx-1 size-2 rounded-full ${agent.live_version === null ? "bg-ink-4" : "bg-ink"}`}
                  />
                  <span className="truncate">{agent.name}</span>
                </NavLink>
              ))}
              {me.permissions.includes("edit_agents") && (
                <Link to="/admin/agents/new" className="flex h-9 items-center px-2.5 text-[13.5px] font-medium text-ink-3 hover:text-ink">
                  + New Agent
                </Link>
              )}
            </>
          )}
          <p className="px-2.5 pt-[18px] pb-1.5 text-xs font-medium text-ink-3">Workspace</p>
          {NAV.slice(5).map(({ to, label, end, icon: Icon }) => (
            <NavLink key={to} to={to} end={end} className={navItem}>
              <Icon className="opacity-75" />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="flex items-center gap-2.5 p-2.5 text-[13px] font-medium">
          <span className="grid size-7 place-items-center rounded-full bg-[#dcdcd8] text-[11px] font-semibold text-ink-2">
            {me.name.slice(0, 2).toUpperCase()}
          </span>
          <span className="min-w-0 flex-1 leading-tight">
            <span className="block truncate">{me.name}</span>
            <span className="text-xs font-normal text-ink-3">{KIND_LABEL[me.kind]}</span>
          </span>
          <button
            type="button"
            aria-label="Sign out"
            title="Sign out"
            onClick={() => void signOut()}
            className="press grid size-8 place-items-center rounded-full text-ink-3 hover:bg-black/5 hover:text-ink"
          >
            <Exit />
          </button>
        </div>
      </aside>
      <main className="m-2 ml-0 min-h-0 overflow-y-auto rounded-2xl bg-white px-7 py-[22px] shadow-[0_0_0_0.5px_rgb(0_0_0/0.08),0_1px_3px_rgb(0_0_0/0.04)]">
        <div key={pathname} className="flex flex-col gap-8">
          <Routes>
            <Route index element={<Overview />} />
            <Route path="conversations" element={<ConversationList />} />
            <Route path="conversations/:id" element={<ConversationDetailPage />} />
            <Route path="leads" element={<LeadList />} />
            <Route path="leads/:id" element={<LeadDetailPage />} />
            <Route path="escalations" element={<EscalationsPage />} />
            <Route path="knowledge" element={<KnowledgeList />} />
            <Route path="knowledge/:id" element={<KnowledgeSourcePage />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="*" element={<p className="text-ink-2">Page not found.</p>} />
          </Routes>
        </div>
      </main>
    </div>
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

  if (!error) {
    return (
      <Centered>
        <span className="shimmer">Signing in…</span>
      </Centered>
    );
  }
  return (
    <Centered>
      <p role="alert" className="text-alert">
        {error}
      </p>
      <Link to="/admin" className={`${link} mt-4 inline-block`}>
        Back to sign-in
      </Link>
    </Centered>
  );
}
