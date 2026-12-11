import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router";

import {
  type AgentDetail,
  type EvalRun,
  type EvalRunDetail,
  type Monitoring,
  type Permission,
  type ReleaseEntry,
  type VersionRow,
  releaseApi,
} from "../api/org";
import { useAdminSession } from "./session";
import { BuilderChat, JsonEditor, Playground } from "./Studio";
import { ErrorLine, Loading, Section, ms, pct, primary, secondary, useAction, useLoad, when } from "./ui";

const POLL_MS = 2000;

const STATUS_STYLE: Record<string, string> = {
  candidate: "bg-slate-100 text-slate-700",
  queued: "bg-slate-100 text-slate-700",
  running: "bg-amber-50 text-amber-800",
  passed: "bg-emerald-50 text-emerald-800",
  approved: "bg-indigo-50 text-indigo-700",
  failed: "bg-red-50 text-red-700",
};

function Badge({ value }: { value: string }) {
  return <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLE[value] ?? ""}`}>{value}</span>;
}

type Loaded = { agent: AgentDetail; monitoring: Monitoring };

export function AgentPage() {
  const { token } = useAdminSession();
  const { id = "" } = useParams();
  const load = useCallback(async (): Promise<Loaded> => {
    const [agent, monitoring] = await Promise.all([releaseApi.agent(token, id), releaseApi.monitoring(token, id)]);
    return { agent, monitoring };
  }, [token, id]);
  const { state, reload } = useLoad(load);
  const running =
    state.phase === "ready" &&
    state.data.agent.versions.some((v) => v.latest_run && ["queued", "running"].includes(v.latest_run.status));

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [running, reload]);

  return (
    <Loading state={state}>
      {({ agent, monitoring }) => (
        <div className="flex flex-col gap-6">
          <Link to="/admin" className="text-sm text-indigo-700 underline">
            ← Overview
          </Link>
          <div>
            <h2 className="text-lg font-semibold">{agent.name}</h2>
            <p className="text-sm text-slate-600">
              {agent.live_version === null ? "Not live" : `Live Version ${agent.live_version}`}
            </p>
          </div>
          <DraftPanel agent={agent} onChange={reload} />
          <Versions agent={agent} onChange={reload} />
          <ReleaseLog releases={monitoring.windows.map((window) => window.release)} />
          <MonitoringTable monitoring={monitoring} />
        </div>
      )}
    </Loading>
  );
}

const DRAFT_TABS = ["Builder", "JSON", "Playground"] as const;
type DraftTab = (typeof DRAFT_TABS)[number];

function DraftPanel({ agent, onChange }: { agent: AgentDetail; onChange: () => void }) {
  const { token, me } = useAdminSession();
  const [tab, setTab] = useState<DraftTab>("Builder");
  const { error, busy, run } = useAction(onChange);
  const canEdit = me.permissions.includes("edit_agents");
  const canRelease = me.permissions.includes("release_agents");

  return (
    <section className="rounded-lg border border-slate-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2">
        <h3 className="text-sm font-semibold">
          Draft <span className="font-normal text-slate-500">revision {agent.draft_revision}</span>
        </h3>
        {canRelease && (
          <button type="button" className={primary} disabled={busy} onClick={() => void run(() => releaseApi.submit(token, agent.id))}>
            Submit as Version
          </button>
        )}
      </div>
      <ErrorLine error={error} />
      {canEdit ? (
        <>
          <nav className="flex gap-1 border-b border-slate-100 px-4 pt-2 text-sm">
            {DRAFT_TABS.map((name) => (
              <button
                key={name}
                type="button"
                onClick={() => setTab(name)}
                className={`rounded-t-md px-3 py-1.5 ${tab === name ? "bg-indigo-50 text-indigo-700" : "text-slate-600 hover:bg-slate-100"}`}
              >
                {name}
              </button>
            ))}
          </nav>
          <div className="p-4">
            <div hidden={tab !== "Builder"}>
              <BuilderChat agent={agent} onApplied={onChange} />
            </div>
            <div hidden={tab !== "JSON"}>
              <JsonEditor agent={agent} onSaved={onChange} />
            </div>
            <div hidden={tab !== "Playground"}>
              <Playground agent={agent} />
            </div>
          </div>
        </>
      ) : (
        <pre className="overflow-x-auto p-4 text-xs">{JSON.stringify(agent.draft_config, null, 2)}</pre>
      )}
    </section>
  );
}

function runSummary(run: EvalRun | null) {
  if (!run) return "not evaluated";
  if (run.status === "queued" || run.status === "running") return `evaluation ${run.status}…`;
  const failed = run.mandatory_failed.length ? ` · Mandatory failed: ${run.mandatory_failed.join(", ")}` : "";
  return `${run.passed_count}/${run.case_count} cases passed${failed}`;
}

function Versions({ agent, onChange }: { agent: AgentDetail; onChange: () => void }) {
  const { token, me } = useAdminSession();
  const { error, busy, run } = useAction(onChange);
  const [shown, setShown] = useState<string | null>(null);
  const can = (permission: Permission) => me.permissions.includes(permission);
  const act = (version: VersionRow, action: "approve" | "publish" | "rollback") => {
    if (action === "approve") return run(() => releaseApi.approve(token, agent.id, version.number));
    const reason = window.prompt(`Reason for ${action === "publish" ? "publishing" : "rolling back to"} Version ${version.number}`) ?? "";
    if (action === "publish") return run(() => releaseApi.publish(token, agent.id, version.number, reason));
    return run(() => releaseApi.rollback(token, agent.id, version.number, reason));
  };

  return (
    <Section title="Versions" empty={agent.versions.length === 0}>
      {error && (
        <li>
          <ErrorLine error={error} />
        </li>
      )}
      {agent.versions.map((version) => (
        <li key={version.number} className="border-b border-slate-100 px-4 py-3 text-sm last:border-0">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">Version {version.number}</span>
              <Badge value={version.status} />
              {version.live && <span className="rounded-full bg-emerald-600 px-2 py-0.5 text-xs text-white">live</span>}
              <span className="text-slate-500">{runSummary(version.latest_run)}</span>
            </div>
            <div className="flex flex-wrap gap-2">
              {version.latest_run && (
                <button
                  type="button"
                  className={secondary}
                  onClick={() => setShown(shown === version.latest_run?.id ? null : (version.latest_run?.id ?? null))}
                >
                  {shown === version.latest_run.id ? "Hide results" : "Results"}
                </button>
              )}
              {can("run_evals") && (
                <button
                  type="button"
                  className={secondary}
                  disabled={busy}
                  onClick={() => void run(() => releaseApi.evaluate(token, agent.id, version.number))}
                >
                  Run evaluation
                </button>
              )}
              {can("release_agents") && !version.live && (
                <>
                  {version.status !== "approved" && (
                    <button type="button" className={secondary} disabled={busy} onClick={() => void act(version, "approve")}>
                      Approve
                    </button>
                  )}
                  {version.published_before ? (
                    <button type="button" className={secondary} disabled={busy} onClick={() => void act(version, "rollback")}>
                      Roll back to this
                    </button>
                  ) : (
                    <button type="button" className={primary} disabled={busy} onClick={() => void act(version, "publish")}>
                      Publish
                    </button>
                  )}
                </>
              )}
            </div>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            {version.config_hash.slice(0, 12)} · submitted {when(version.created_at)} by {version.submitted_by ?? "unknown"}
            {version.approved_by && ` · approved by ${version.approved_by} ${when(version.approved_at)}`}
          </p>
          {shown && shown === version.latest_run?.id && <RunResults runId={shown} />}
        </li>
      ))}
    </Section>
  );
}

function RunResults({ runId }: { runId: string }) {
  const { token } = useAdminSession();
  const { state } = useLoad(useCallback((): Promise<EvalRunDetail> => releaseApi.run(token, runId), [token, runId]));
  return (
    <div className="mt-3 rounded-md border border-slate-200">
      <Loading state={state}>
        {(detail) => (
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-500">
              <tr>
                <th className="px-2 py-1">#</th>
                <th className="px-2 py-1">Case</th>
                <th className="px-2 py-1">Kind</th>
                <th className="px-2 py-1">Result</th>
                <th className="px-2 py-1 text-right">Time</th>
              </tr>
            </thead>
            <tbody>
              {detail.results.map((result) => (
                <tr key={result.case_id} className="border-t border-slate-100 align-top">
                  <td className="px-2 py-1">{result.number}</td>
                  <td className="px-2 py-1">
                    {result.title}
                    {!result.passed &&
                      result.checks
                        .filter((check) => !check.passed)
                        .map((check) => (
                          <p key={JSON.stringify(check.check)} className="text-red-700">
                            {JSON.stringify(check.check)}: {check.detail}
                          </p>
                        ))}
                    {result.error && <p className="text-red-700">{result.error}</p>}
                  </td>
                  <td className="px-2 py-1">{result.mandatory ? "Mandatory" : "scored"}</td>
                  <td className="px-2 py-1">
                    <Badge value={result.passed ? "passed" : "failed"} />
                  </td>
                  <td className="px-2 py-1 text-right">{ms(result.latency_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Loading>
    </div>
  );
}

function ReleaseLog({ releases }: { releases: ReleaseEntry[] }) {
  return (
    <Section title="Releases" empty={releases.length === 0}>
      {releases.map((release) => (
        <li key={release.id} className="flex justify-between gap-4 border-b border-slate-100 px-4 py-2 text-sm last:border-0">
          <span>
            <span className="font-medium">{release.action === "publish" ? "Published" : "Rolled back to"}</span> Version{" "}
            {release.version}
            {release.reason && <span className="text-slate-500"> · {release.reason}</span>}
          </span>
          <span className="text-slate-500">
            {release.actor} · {when(release.created_at)}
          </span>
        </li>
      ))}
    </Section>
  );
}


function MonitoringTable({ monitoring }: { monitoring: Monitoring }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white">
      <h3 className="border-b border-slate-200 px-4 py-2 text-sm font-semibold">Monitoring by release</h3>
      <p className="px-4 pt-2 text-xs text-slate-500">
        Live traffic only; Evaluation Run and Playground Sandboxes are excluded.{" "}
        {monitoring.tracing_enabled
          ? `Traces: Langfuse (${monitoring.langfuse_host}), filter by tags agent:<agent id> and version:<n>.`
          : "Langfuse tracing is off (no keys configured)."}
      </p>
      <div className="overflow-x-auto p-2">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-slate-500">
            <tr>
              {["Release", "Since", "Conversations", "Turns", "Errors", "p50", "p95", "Tokens/Turn", "Leads", "Escalations"].map(
                (heading) => (
                  <th key={heading} className="px-2 py-1 font-medium">
                    {heading}
                  </th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {monitoring.windows.map(({ release, metrics }) => (
              <tr key={release.id} className="border-t border-slate-100">
                <td className="px-2 py-1">
                  {release.action} v{release.version}
                </td>
                <td className="px-2 py-1 text-slate-500">{when(release.created_at)}</td>
                <td className="px-2 py-1">{metrics.conversations}</td>
                <td className="px-2 py-1">{metrics.turns}</td>
                <td className="px-2 py-1">{pct(metrics.error_rate)}</td>
                <td className="px-2 py-1">{ms(metrics.p50_latency_ms)}</td>
                <td className="px-2 py-1">{ms(metrics.p95_latency_ms)}</td>
                <td className="px-2 py-1">{metrics.avg_tokens === null ? "–" : Math.round(metrics.avg_tokens)}</td>
                <td className="px-2 py-1">{metrics.leads}</td>
                <td className="px-2 py-1">{metrics.escalations}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
