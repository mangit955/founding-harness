import { type CSSProperties, type ReactNode, useCallback, useMemo, useState } from "react";
import { Link } from "react-router";

import {
  type AgentDetail,
  type Escalation,
  type LeadSummary,
  type Monitoring,
  orgApi,
  releaseApi,
} from "../api/org";
import { CountUp } from "../design/CountUp";
import { GlassButton, GlassSurface } from "../design/Glass";
import { GlassTabs } from "../design/Tabs";
import { Check } from "../design/icons";
import { RunCells } from "./EvalCells";
import { useAdminSession } from "./session";
import { Loading, PageTitle, ago, label, ms, pct, useLoad, when } from "./ui";

type AgentView = { agent: AgentDetail; monitoring: Monitoring };

type Overview = { agents: AgentView[]; leads: LeadSummary[]; escalations: Escalation[] };

export function Overview() {
  const { token } = useAdminSession();
  const load = useCallback(async (): Promise<Overview> => {
    const [summaries, leads, escalations] = await Promise.all([
      orgApi.agents(token),
      orgApi.leads(token),
      orgApi.escalations(token),
    ]);
    const agents = await Promise.all(
      summaries.map(async (summary) => {
        const [agent, monitoring] = await Promise.all([
          releaseApi.agent(token, summary.id),
          releaseApi.monitoring(token, summary.id),
        ]);
        return { agent, monitoring };
      }),
    );
    return { agents, leads, escalations };
  }, [token]);
  const { state, reload } = useLoad(load);
  return <Loading state={state}>{(data) => <Dashboard data={data} onChange={reload} />}</Loading>;
}

function Dashboard({ data, onChange }: { data: Overview; onChange: () => void }) {
  const [agentId, setAgentId] = useState(data.agents[0]?.agent.id ?? "");
  const selected = data.agents.find((view) => view.agent.id === agentId) ?? data.agents[0];
  const open = data.escalations.filter((escalation) => escalation.status === "open");
  const oldest = open.at(-1);
  const current = selected?.monitoring.windows[0];

  return (
    <>
      <PageTitle
        aside={
          data.agents.length > 1 && (
            <GlassTabs
              label="Agent"
              options={data.agents.map(({ agent }) => ({ value: agent.id, label: agent.name }))}
              value={selected?.agent.id ?? ""}
              onChange={setAgentId}
            />
          )
        }
      >
        Overview
      </PageTitle>
      <div className="-mt-2 grid grid-cols-4 border-y border-line">
        <Stat label="Recent Leads" value={<CountUp value={data.leads.length} />} note="Latest 100 with consent" />
        <Stat
          label="Open escalations"
          value={<CountUp value={open.length} />}
          note={oldest ? `In latest 100 · oldest waiting ${ago(oldest.created_at)}` : "None in latest 100"}
          alert={open.length > 0}
        />
        <Stat
          label={current ? `Conversations since v${current.release.version}` : "Conversations"}
          value={<CountUp value={current?.metrics.conversations ?? 0} />}
          note={current ? `${current.metrics.turns} Turns · ${pct(current.metrics.error_rate)} errors` : "Not released yet"}
        />
        <Stat
          label="Turn latency"
          value={
            current?.metrics.p50_latency_ms == null ? (
              <span className="text-ink-4">–</span>
            ) : (
              <>
                {ms(current.metrics.p50_latency_ms)} <small className="text-[15px] font-medium text-ink-4">p50</small>{" "}
                {ms(current.metrics.p95_latency_ms)} <small className="text-[15px] font-medium text-ink-4">p95</small>
              </>
            )
          }
          note={!selected ? "No Agents" : current?.metrics.turns ? `${selected.agent.name}, live traffic` : "No live Turns yet"}
        />
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)_400px] gap-0">
        <NeedsYou data={data} onChange={onChange} />
        <div className="flex flex-col gap-7 border-l border-line pl-6">
          {selected && <ReleaseChart view={selected} />}
          {selected && <LatestEvaluation agent={selected.agent} />}
          {selected && <Releases view={selected} />}
        </div>
      </div>
    </>
  );
}

function Stat({ label, value, note, alert = false }: { label: string; value: ReactNode; note: string; alert?: boolean }) {
  return (
    <div className="border-l border-line px-5 pt-4 pb-[18px] first:border-l-0 first:pl-0">
      <p className="text-[12.5px] font-medium text-ink-3">{label}</p>
      <p className="display tnum mt-1.5 text-[30px] font-semibold tracking-[-0.035em]">{value}</p>
      <p className={`mt-0.5 text-[12.5px] ${alert ? "text-alert" : "text-ink-2"}`}>{note}</p>
    </div>
  );
}

type Item = {
  key: string;
  kind: "Escalation" | "Lead" | "Release";
  title: string;
  detail: string;
  at: string;
  to: string;
  escalationId?: string;
  badge: string;
};

const KIND_DOT: Record<Item["kind"], string> = { Escalation: "bg-[#e0533f]", Lead: "bg-ink", Release: "bg-ink-4" };

const RECENT_LEADS_SHOWN = 5;

function queue({ agents, leads, escalations }: Overview): Item[] {
  const items: Item[] = [];
  for (const escalation of escalations) {
    if (escalation.status !== "open") continue;
    items.push({
      key: `e${escalation.id}`,
      kind: "Escalation",
      title: escalation.reason,
      detail: `Conversation ${escalation.conversation_id.slice(0, 8)}`,
      at: escalation.created_at,
      to: `/admin/conversations/${escalation.conversation_id}`,
      escalationId: escalation.id,
      badge: "!",
    });
  }
  for (const lead of leads.slice(0, RECENT_LEADS_SHOWN)) {
    const who = [lead.name, lead.company].filter(Boolean).join(" · ") || lead.email;
    const next = lead.next_action ? `next: ${label(lead.next_action)}` : "summary pending";
    const intent = lead.commercial_intent ? `${lead.commercial_intent} intent · ` : "";
    items.push({
      key: `l${lead.id}`,
      kind: "Lead",
      title: who,
      detail: `${lead.email} · ${intent}${next}`,
      at: lead.updated_at,
      to: `/admin/leads/${lead.id}`,
      badge: (lead.name ?? lead.email).slice(0, 2).toUpperCase(),
    });
  }
  for (const { agent } of agents) {
    for (const version of agent.versions) {
      if (version.live || version.published_before || version.number <= (agent.live_version ?? 0)) continue;
      const run = version.latest_run;
      items.push({
        key: `v${agent.id}${version.number}`,
        kind: "Release",
        title: `Version ${version.number} of ${agent.name} is ${version.status === "approved" ? "approved, not published" : version.status}`,
        detail: run ? `${run.passed_count}/${run.case_count} cases passed · ${run.status}` : "Not evaluated yet",
        at: version.approved_at ?? version.created_at,
        to: `/admin/agents/${agent.id}`,
        badge: `v${version.number}`,
      });
    }
  }
  return items.sort((a, b) => b.at.localeCompare(a.at));
}

function NeedsYou({ data, onChange }: { data: Overview; onChange: () => void }) {
  const { token, me } = useAdminSession();
  const items = useMemo(() => queue(data), [data]);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canResolve = me.permissions.includes("handle_escalations");

  const toggle = (id: string) =>
    setPicked((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const resolve = async () => {
    setBusy(true);
    setError(null);
    const resolved = new Set<string>();
    try {
      for (const id of picked) {
        await orgApi.resolveEscalation(token, id);
        resolved.add(id);
      }
    } catch {
      setError("Some escalations could not be resolved. Try again.");
    } finally {
      setBusy(false);
      setPicked((current) => new Set([...current].filter((id) => !resolved.has(id))));
      onChange();
    }
  };

  return (
    <section className="relative min-w-0 pt-[22px] pr-7">
      <div className="mb-2.5 flex items-baseline justify-between">
        <h2 className="text-[15px] font-semibold tracking-[-0.01em]">Needs you</h2>
        <span className="text-[12.5px] text-ink-3">
          {items.length} {items.length === 1 ? "item" : "items"} · newest first
        </span>
      </div>
      {error && (
        <p role="alert" className="mb-2 text-sm text-alert">
          {error}
        </p>
      )}
      {items.length === 0 ? (
        <p className="border-t border-line py-6 text-sm text-ink-3">Nothing needs you right now.</p>
      ) : (
        <ul>
          {items.map((item, index) => {
            const selectable = Boolean(item.escalationId) && canResolve;
            const on = item.escalationId !== undefined && picked.has(item.escalationId);
            return (
              <li
                key={item.key}
                className={`rise grid h-[62px] grid-cols-[22px_30px_minmax(0,1fr)_auto] items-center gap-3 border-t border-line-soft transition-colors first:border-t-0 hover:bg-paper ${
                  on ? "bg-[#f7f7f5]" : ""
                }`}
                style={{ "--i": Math.min(index, 8) } as CSSProperties}
              >
                {selectable && item.escalationId ? (
                  <button
                    type="button"
                    role="checkbox"
                    aria-checked={on}
                    aria-label={`Select escalation: ${item.title}`}
                    onClick={() => toggle(item.escalationId ?? "")}
                    className={`grid size-[18px] place-items-center rounded-md transition-[background,box-shadow] duration-200 ${
                      on ? "pop bg-ink text-white" : "shadow-[inset_0_0_0_1.5px_#cfcfcb]"
                    }`}
                  >
                    {on && <Check width={11} height={11} />}
                  </button>
                ) : (
                  <span />
                )}
                <span
                  className={`grid size-[30px] place-items-center rounded-full text-[11px] font-semibold ${
                    item.kind === "Release" ? "bg-ink text-white" : "bg-[#efefec] text-ink-2"
                  }`}
                >
                  {item.badge}
                </span>
                <Link to={item.to} className="min-w-0">
                  <span className="block truncate text-sm font-medium">{item.title}</span>
                  <span className="mt-0.5 block truncate text-[12.5px] text-ink-3">{item.detail}</span>
                </Link>
                <span className="text-right">
                  <span className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-ink-2">
                    <i className={`size-1.5 rounded-full ${KIND_DOT[item.kind]}`} />
                    {item.kind}
                  </span>
                  <span className="tnum mt-[3px] block text-xs text-ink-4">{ago(item.at)}</span>
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {picked.size > 0 && (
        <div className="pointer-events-none sticky bottom-6 flex justify-center pt-4">
          <GlassSurface
            glass={{ bend: 36, blur: 7, rim: 22 }}
            className="raise pointer-events-auto flex h-14 items-center gap-2 rounded-[28px] pr-2 pl-5 text-[13.5px] font-medium"
          >
            <span className="tnum flex h-6 items-center border-r border-black/10 pr-2.5">{picked.size} selected</span>
            <GlassButton onClick={() => setPicked(new Set())} disabled={busy}>
              Clear
            </GlassButton>
            <GlassButton tone="ink" onClick={() => void resolve()} disabled={busy}>
              {busy ? "Resolving…" : "Resolve"}
            </GlassButton>
          </GlassSurface>
        </div>
      )}
    </section>
  );
}

function ReleaseChart({ view }: { view: AgentView }) {
  const windows = [...view.monitoring.windows].reverse();
  const [hover, setHover] = useState<number | null>(null);
  const peak = Math.max(1, ...windows.map((window) => window.metrics.turns));
  const shown = hover === null ? null : windows[hover];

  return (
    <section className="pt-[22px]">
      <div className="mb-2.5 flex items-baseline justify-between">
        <h2 className="text-[15px] font-semibold tracking-[-0.01em]">Turns by release</h2>
        <span className="text-[12.5px] text-ink-3">Live traffic only</span>
      </div>
      {windows.length === 0 ? (
        <p className="text-sm text-ink-3">{view.agent.name} has not been released yet.</p>
      ) : (
        <div className="relative">
          <div className="flex h-[118px] items-end gap-[5px]" onMouseLeave={() => setHover(null)}>
            {windows.map((window, index) => (
              <button
                key={window.release.id}
                type="button"
                aria-label={`v${window.release.version}: ${window.metrics.turns} Turns`}
                onMouseEnter={() => setHover(index)}
                onFocus={() => setHover(index)}
                className="flex h-full max-w-14 flex-1 flex-col justify-end"
              >
                <span
                  className={`bar-grow block rounded-[3px] transition-colors ${hover === index ? "bg-ink-2" : "bg-[#1d1d20]"}`}
                  style={{ height: `${Math.max(4, (window.metrics.turns / peak) * 100)}%`, "--k": index } as CSSProperties}
                />
              </button>
            ))}
          </div>
          <div className="mt-1.5 flex gap-[5px]">
            {windows.map((window) => (
              <span key={window.release.id} className="max-w-14 flex-1 text-center font-mono text-[11px] text-ink-3">
                v{window.release.version}
              </span>
            ))}
          </div>
          {shown && (
            <GlassSurface
              glass={{ bend: 30, blur: 9, rim: 14 }}
              className="!absolute top-1 left-1/2 z-10 -translate-x-1/2 rounded-xl !bg-[#fafaf9]/80 px-3 py-2 text-xs leading-normal whitespace-nowrap"
            >
              <b className="font-semibold">
                {shown.release.action === "publish" ? "Published" : "Rolled back to"} v{shown.release.version}
              </b>{" "}
              <span className="text-ink-3">{when(shown.release.created_at)}</span>
              <br />
              <span className="tnum text-ink-2">
                {shown.metrics.turns} Turns · {shown.metrics.conversations} conversations · p95 {ms(shown.metrics.p95_latency_ms)}
              </span>
            </GlassSurface>
          )}
        </div>
      )}
    </section>
  );
}

function LatestEvaluation({ agent }: { agent: AgentDetail }) {
  const live = agent.versions.find((version) => version.live);
  const run = live?.latest_run;
  return (
    <section>
      <div className="mb-2.5 flex items-baseline justify-between">
        <h2 className="text-[15px] font-semibold tracking-[-0.01em]">
          Evaluation{" "}
          {live && <span className="font-mono text-[12.5px] font-medium text-ink-3">v{live.number}</span>}
        </h2>
        {live && (
          <span className="flex items-center gap-1.5 text-xs font-medium text-ok">
            <i className="size-1.5 rounded-full bg-[#22a05a] shadow-[0_0_0_3px_rgb(34_160_90/0.14)]" />
            Live
          </span>
        )}
      </div>
      {!run ? (
        <p className="text-sm text-ink-3">{live ? "The live Version has no Evaluation Run yet." : "No live Version."}</p>
      ) : run.status === "queued" || run.status === "running" ? (
        <p className="text-sm text-ink-3">
          <span className="shimmer">Evaluation {run.status}…</span>
        </p>
      ) : (
        <RunCells runId={run.id} />
      )}
    </section>
  );
}

function Releases({ view }: { view: AgentView }) {
  const entries = view.monitoring.windows.map((window) => window.release);
  return (
    <section>
      <div className="mb-1 flex items-baseline justify-between">
        <h2 className="text-[15px] font-semibold tracking-[-0.01em]">Releases</h2>
        <Link to={`/admin/agents/${view.agent.id}`} className="text-[12.5px] text-ink-3 hover:text-ink">
          Open Studio →
        </Link>
      </div>
      {entries.length === 0 ? (
        <p className="text-sm text-ink-3">No releases yet.</p>
      ) : (
        <ul>
          {entries.map((entry) => (
            <li key={entry.id} className="flex justify-between gap-3 border-t border-line-soft py-2.5 text-[12.5px] text-ink-2 first:border-t-0">
              <span className="min-w-0 truncate">
                <b className="font-mono font-semibold text-ink">v{entry.version}</b>&nbsp;{" "}
                {entry.action === "publish" ? "Published" : "Rolled back"} by {entry.actor}
              </span>
              <span className="shrink-0 text-ink-3">{ago(entry.created_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
