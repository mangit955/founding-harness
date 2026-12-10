import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router";

import {
  type AgentDetail,
  type EvalRun,
  type EvalRunDetail,
  type Monitoring,
  type ReleaseEntry,
  type VersionRow,
  releaseApi,
} from "../api/org";
import { useAdminSession } from "./session";
import { Loading, Section, failure, useLoad, when } from "./ui";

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

type Loaded = { agent: AgentDetail; releases: ReleaseEntry[]; monitoring: Monitoring };

export function AgentPage() {
  const { token } = useAdminSession();
  const { id = "" } = useParams();
  const load = useCallback(async (): Promise<Loaded> => {
    const [agent, releases, monitoring] = await Promise.all([
      releaseApi.agent(token, id),
      releaseApi.releases(token, id),
      releaseApi.monitoring(token, id),
    ]);
    return { agent, releases, monitoring };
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
      {({ agent, releases, monitoring }) => (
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
          <DraftEditor agent={agent} onChange={reload} />
          <Versions agent={agent} onChange={reload} />
          <ReleaseLog releases={releases} />
          <MonitoringTable monitoring={monitoring} />
        </div>
      )}
    </Loading>
  );
}

function useAction(onDone: () => void) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (action: () => Promise<unknown>) => {
    setError(null);
    setBusy(true);
    try {
      await action();
      onDone();
    } catch (reason) {
      setError(failure(reason));
    } finally {
      setBusy(false);
    }
  };
  return { error, busy, run };
}

function ErrorLine({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <p role="alert" className="border-b border-red-100 bg-red-50 px-4 py-2 text-sm text-red-700">
      {error}
    </p>
  );
}

const button = "rounded-md px-3 py-1.5 text-sm font-medium disabled:opacity-50";
const primary = `${button} bg-indigo-600 text-white hover:bg-indigo-500`;
const secondary = `${button} border border-slate-300 bg-white text-slate-700 hover:bg-slate-50`;

function DraftEditor({ agent, onChange }: { agent: AgentDetail; onChange: () => void }) {
  const { token, me } = useAdminSession();
  const [instructions, setInstructions] = useState(agent.draft_config.instructions);
  const [policy, setPolicy] = useState(agent.draft_config.policy);
  const { error, busy, run } = useAction(onChange);
  const canEdit = me.permissions.includes("edit_agents");
  const canRelease = me.permissions.includes("release_agents");
  const changed =
    instructions !== agent.draft_config.instructions ||
    JSON.stringify(policy) !== JSON.stringify(agent.draft_config.policy);

  useEffect(() => {
    setInstructions(agent.draft_config.instructions);
    setPolicy(agent.draft_config.policy);
  }, [agent.draft_config]);

  const save = () =>
    run(() =>
      releaseApi.saveDraft(token, agent.id, agent.draft_revision, { ...agent.draft_config, instructions, policy }),
    );
  const submit = () => run(() => releaseApi.submit(token, agent.id));

  return (
    <section className="rounded-lg border border-slate-200 bg-white">
      <h3 className="border-b border-slate-200 px-4 py-2 text-sm font-semibold">
        Draft <span className="font-normal text-slate-500">revision {agent.draft_revision}</span>
      </h3>
      <ErrorLine error={error} />
      <div className="flex flex-col gap-3 p-4">
        <label className="text-sm text-slate-600" htmlFor="instructions">
          Instructions
        </label>
        <textarea
          id="instructions"
          value={instructions}
          onChange={(event) => setInstructions(event.target.value)}
          readOnly={!canEdit}
          rows={7}
          className="w-full rounded-md border border-slate-300 p-2 font-mono text-sm"
        />
        <p className="text-sm text-slate-600">Execution Policy</p>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {Object.entries(policy).map(([key, value]) => (
            <label key={key} className="flex flex-col text-xs text-slate-500">
              {key.replaceAll("_", " ")}
              <input
                name={key}
                type="number"
                value={value}
                readOnly={!canEdit}
                onChange={(event) => setPolicy({ ...policy, [key]: Number(event.target.value) })}
                className="mt-1 rounded-md border border-slate-300 px-2 py-1 text-sm text-slate-900"
              />
            </label>
          ))}
        </div>
        <div className="flex gap-2">
          {canEdit && (
            <button type="button" className={secondary} disabled={busy || !changed} onClick={() => void save()}>
              Save Draft
            </button>
          )}
          {canRelease && (
            <button type="button" className={primary} disabled={busy || changed} onClick={() => void submit()}>
              Submit as Version
            </button>
          )}
        </div>
      </div>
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
  const can = (permission: string) => me.permissions.includes(permission);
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
                  <td className="px-2 py-1 text-right">{(result.latency_ms / 1000).toFixed(1)} s</td>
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

const ms = (value: number | null) => (value === null ? "–" : `${(value / 1000).toFixed(1)} s`);
const pct = (value: number | null) => (value === null ? "–" : `${(value * 100).toFixed(0)}%`);

function MonitoringTable({ monitoring }: { monitoring: Monitoring }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white">
      <h3 className="border-b border-slate-200 px-4 py-2 text-sm font-semibold">Monitoring by release</h3>
      <p className="px-4 pt-2 text-xs text-slate-500">
        Live traffic only; Evaluation Run Sandboxes are excluded.{" "}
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
                  {release.action === "publish" ? "publish" : "rollback"} v{release.version}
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
