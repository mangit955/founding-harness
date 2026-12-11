import { type ReactNode, useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router";

import {
  type AgentDetail,
  type EvalRun,
  type Monitoring,
  type Permission,
  type VersionRow,
  releaseApi,
} from "../api/org";
import { GlassButton } from "../design/Glass";
import { SlideToConfirm } from "../design/SlideToConfirm";
import { GlassTabs } from "../design/Tabs";
import { Back, Mark } from "../design/icons";
import { Cells, mandatoryScore, useRunDetail } from "./EvalCells";
import { useAdminSession } from "./session";
import { type Builder, BuilderColumn, JsonEditor, Panel, Playground, ProposalDiff, useBuilder } from "./Studio";
import { ErrorLine, Loading, ms, pct, useAction, useLoad, when } from "./ui";

const POLL_MS = 2000;

type StudioTab = "build" | "evaluate" | "json" | "releases";

const TABS: readonly { value: StudioTab; label: string }[] = [
  { value: "build", label: "Build" },
  { value: "evaluate", label: "Evaluate" },
  { value: "json", label: "JSON" },
  { value: "releases", label: "Releases" },
];

function Frame({ title, chip, center, actions, children }: { title: string; chip?: ReactNode; center?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="dark grid h-dvh grid-rows-[64px_minmax(0,1fr)] bg-night text-snow">
      <header className="grid grid-cols-[1fr_auto_1fr] items-center gap-3 px-4">
        <div className="flex min-w-0 items-center gap-3">
          <Link to="/admin" aria-label="Back to admin" className="press grid size-7 shrink-0 place-items-center rounded-lg bg-snow">
            <Mark size={14} />
          </Link>
          <p className="flex min-w-0 items-center gap-2 text-sm text-fog">
            <Link to="/admin" className="hover:text-snow">
              Studio
            </Link>
            <span className="opacity-40">/</span>
            <b className="truncate font-semibold text-snow">{title}</b>
          </p>
          {chip}
        </div>
        <div>{center}</div>
        <div className="flex items-center justify-end gap-2">{actions}</div>
      </header>
      {children}
    </div>
  );
}

const isPending = (run: EvalRun | null) => run !== null && (run.status === "queued" || run.status === "running");

type Loaded = { agent: AgentDetail; monitoring: Monitoring };

export function StudioPage() {
  const { token, me } = useAdminSession();
  const { id = "" } = useParams();
  const load = useCallback(async (): Promise<Loaded> => {
    const [agent, monitoring] = await Promise.all([releaseApi.agent(token, id), releaseApi.monitoring(token, id)]);
    return { agent, monitoring };
  }, [token, id]);
  const { state, reload } = useLoad(load);
  const canEdit = me.permissions.includes("edit_agents");
  const [tab, setTab] = useState<StudioTab>(canEdit ? "build" : "evaluate");
  const running = state.phase === "ready" && state.data.agent.versions.some((version) => isPending(version.latest_run));

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [running, reload]);

  if (state.phase !== "ready") {
    return (
      <Frame title="Agent">
        <div className="p-6">
          <Loading state={state}>{() => null}</Loading>
        </div>
      </Frame>
    );
  }
  return <Studio data={state.data} tab={tab} onTab={setTab} onChange={reload} />;
}

const newest = (agent: AgentDetail) =>
  agent.versions.reduce<VersionRow | null>((top, version) => (!top || version.number > top.number ? version : top), null);

function Studio({ data, tab, onTab, onChange }: { data: Loaded; tab: StudioTab; onTab: (tab: StudioTab) => void; onChange: () => void }) {
  const { token, me } = useAdminSession();
  const { agent, monitoring } = data;
  const builder = useBuilder(agent, onChange);
  const evaluate = useAction(onChange);
  const can = (permission: Permission) => me.permissions.includes(permission);
  const latest = newest(agent);
  const tabs = can("edit_agents") ? TABS : TABS.filter((option) => option.value !== "build");

  return (
    <Frame
      title={agent.name}
      chip={
        <span className="flex h-6 shrink-0 items-center gap-1.5 rounded-[7px] bg-white/[0.06] px-2.5 font-mono text-xs text-mist shadow-[inset_0_0_0_0.5px_rgb(255_255_255/0.08)]">
          <i className="size-1.5 rounded-full bg-amber-dot" />
          Draft r{agent.draft_revision}
        </span>
      }
      center={<GlassTabs label="Studio view" options={tabs} value={tab} onChange={onTab} />}
      actions={
        <>
          <span className="mr-1 text-[12.5px] text-fog">
            {agent.live_version === null ? "Not live" : `Live v${agent.live_version}`}
          </span>
          {can("run_evals") && latest && (
            <GlassButton
              disabled={evaluate.busy || isPending(latest.latest_run)}
              onClick={() => void evaluate.run(() => releaseApi.evaluate(token, agent.id, latest.number))}
            >
              {isPending(latest.latest_run) ? "Evaluating…" : `Run evals on v${latest.number}`}
            </GlassButton>
          )}
        </>
      }
    >
      <div className="min-h-0 px-2 pb-2">
        {evaluate.error && (
          <div className="mb-2">
            <ErrorLine error={evaluate.error} />
          </div>
        )}
        {can("edit_agents") && (
          <TabPanel shown={tab === "build"}>
            <div className="grid h-full min-h-0 grid-cols-[minmax(320px,400px)_minmax(0,1fr)_minmax(300px,380px)] gap-2">
              <BuilderColumn builder={builder} creating={false} />
              <ChangesColumn agent={agent} latest={latest} builder={builder} onChange={onChange} />
              <Playground agent={agent} />
            </div>
          </TabPanel>
        )}
        <TabPanel shown={tab === "evaluate"}>
          <Versions agent={agent} onChange={onChange} />
        </TabPanel>
        <TabPanel shown={tab === "json"}>
          <JsonEditor agent={agent} onSaved={onChange} readOnly={!can("edit_agents")} />
        </TabPanel>
        <TabPanel shown={tab === "releases"}>
          <ReleasesView monitoring={monitoring} />
        </TabPanel>
      </div>
    </Frame>
  );
}

function TabPanel({ shown, children }: { shown: boolean; children: ReactNode }) {
  return (
    <div hidden={!shown} className={shown ? "rise h-full min-h-0" : ""}>
      {children}
    </div>
  );
}

function ChangesColumn({
  agent,
  latest,
  builder,
  onChange,
}: {
  agent: AgentDetail;
  latest: VersionRow | null;
  builder: Builder;
  onChange: () => void;
}) {
  const { token, me } = useAdminSession();
  const submit = useAction(onChange);
  const canRelease = me.permissions.includes("release_agents");
  return (
    <Panel
      title={builder.proposal ? "Proposed changes" : "Changes"}
      aside={<span className="font-mono">{builder.proposal ? `${builder.proposal.changes.length} ${builder.proposal.changes.length === 1 ? "field" : "fields"}` : `Draft r${agent.draft_revision}`}</span>}
      footer={
        canRelease && (
          <SlideToConfirm
            key={agent.draft_revision}
            label={`Slide to submit Draft r${agent.draft_revision} as a Version`}
            workingLabel="Submitting…"
            doneLabel="Submitted · run evals, then approve"
            disabled={builder.busy}
            onConfirm={() => submit.run(() => releaseApi.submit(token, agent.id))}
          />
        )
      }
    >
      <ErrorLine error={submit.error} />
      {builder.proposal ? (
        <ProposalDiff builder={builder} creating={false} />
      ) : (
        <p className="mb-5 text-sm leading-relaxed text-fog">
          Proposed changes appear here as a diff before they touch the Draft. Submit the Draft as a Version to evaluate it.
        </p>
      )}
      {latest && <LatestRun version={latest} />}
    </Panel>
  );
}

function LatestRun({ version }: { version: VersionRow }) {
  const run = version.latest_run;
  return (
    <section>
      <h3 className="mb-2.5 flex items-center justify-between text-xs font-medium tracking-[0.06em] text-fog uppercase">
        Latest Evaluation Run
        <span className="font-mono tracking-normal normal-case">
          v{version.number} · {version.status}
        </span>
      </h3>
      {!run ? (
        <p className="text-sm text-fog">Version {version.number} has not been evaluated yet.</p>
      ) : isPending(run) ? (
        <p className="font-mono text-[12.5px] text-fog">
          <span className="shimmer">
            Evaluation {run.status} on v{version.number}…
          </span>
        </p>
      ) : (
        <RunTable runId={run.id} />
      )}
    </section>
  );
}

function RunTable({ runId }: { runId: string }) {
  const state = useRunDetail(runId);
  return (
    <Loading state={state}>
      {(detail) => {
        const latencies = detail.results.map((result) => result.latency_ms).sort((a, b) => a - b);
        const median = latencies[Math.floor(latencies.length / 2)] ?? null;
        return (
          <>
            <div className="mb-3 grid grid-cols-3 rounded-xl shadow-[inset_0_0_0_0.5px_rgb(255_255_255/0.08)]">
              <Figure label="Scored cases" value={detail.passed_count} of={detail.case_count}>
                <Cells results={detail.results} />
              </Figure>
              <Figure label="Mandatory Cases" value={mandatoryScore(detail.results)}>
                <Cells results={detail.results.filter((result) => result.mandatory)} />
              </Figure>
              <Figure label="Case latency" value={ms(median)}>
                <p className="mt-1 text-[11.5px] text-fog-2">median of {latencies.length} cases</p>
              </Figure>
            </div>
            <ul className="overflow-hidden rounded-xl shadow-[inset_0_0_0_0.5px_rgb(255_255_255/0.08)]">
              {detail.results.map((result) => (
                <li
                  key={result.case_id}
                  className="grid h-10 grid-cols-[18px_minmax(0,1fr)_120px_84px] items-center gap-3 border-t border-white/5 px-3.5 text-[12.5px] text-mist first:border-t-0"
                >
                  <span
                    className={`grid size-[18px] place-items-center rounded-full text-[10px] ${
                      result.passed ? "bg-raised text-[#e5e5e5]" : "bg-rose/16 text-rose-text"
                    }`}
                  >
                    {result.passed ? "✓" : "✕"}
                  </span>
                  <span className="truncate" title={result.error ?? result.title}>
                    <span className="font-mono text-fog-2">{result.number}</span> {result.title}
                  </span>
                  <span className="truncate text-fog">{result.category}</span>
                  <span>
                    {result.mandatory && (
                      <span className="rounded-md bg-white/[0.08] px-[7px] py-0.5 text-[11px] text-mist">Mandatory</span>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          </>
        );
      }}
    </Loading>
  );
}

function Figure({ label, value, of, children }: { label: string; value: ReactNode; of?: number; children: ReactNode }) {
  return (
    <div className="border-l border-white/[0.06] px-4 py-3.5 first:border-l-0">
      <p className="text-xs text-fog">{label}</p>
      <p className="tnum mt-1 mb-2.5 text-2xl font-semibold tracking-[-0.03em]">
        {value}
        {of !== undefined && <small className="text-sm font-medium text-fog-3">/{of}</small>}
      </p>
      {children}
    </div>
  );
}

function runSummary(run: EvalRun | null) {
  if (!run) return "not evaluated";
  if (isPending(run)) return `evaluation ${run.status}…`;
  const failed = run.mandatory_failed.length ? ` · Mandatory failed: ${run.mandatory_failed.join(", ")}` : "";
  return `${run.passed_count}/${run.case_count} cases passed${failed}`;
}

const STATUS_STYLE: Record<string, string> = {
  candidate: "bg-white/[0.08] text-mist",
  passed: "bg-mint/14 text-mint-text",
  approved: "bg-t3/20 text-[#a9c0ff]",
  failed: "bg-rose/16 text-rose-text",
};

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
  const small = "h-8 px-3 text-[12.5px]";

  return (
    <Panel title="Versions" aside={`${agent.versions.length} submitted`} className="mx-auto h-full max-w-5xl">
      <ErrorLine error={error} />
      {agent.versions.length === 0 && <p className="text-sm text-fog">No Versions yet. Submit the Draft from Build.</p>}
      <ul className="flex flex-col gap-2">
        {agent.versions.map((version) => (
          <li key={version.number} className="rise rounded-xl bg-white/[0.02] px-4 py-3 shadow-[inset_0_0_0_0.5px_rgb(255_255_255/0.08)]">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-mono font-semibold">v{version.number}</span>
                <span className={`rounded-md px-2 py-0.5 text-[11.5px] font-medium ${STATUS_STYLE[version.status] ?? ""}`}>
                  {version.status}
                </span>
                {version.live && (
                  <span className="flex items-center gap-1.5 text-xs font-medium text-mint">
                    <i className="size-1.5 rounded-full bg-mint" />
                    Live
                  </span>
                )}
                <span className="text-[12.5px] text-fog">{runSummary(version.latest_run)}</span>
              </div>
              <div className="flex flex-wrap gap-2">
                {version.latest_run && !isPending(version.latest_run) && (
                  <GlassButton
                    className={small}
                    onClick={() => setShown(shown === version.latest_run?.id ? null : (version.latest_run?.id ?? null))}
                  >
                    {shown === version.latest_run.id ? "Hide results" : "Results"}
                  </GlassButton>
                )}
                {can("run_evals") && (
                  <GlassButton
                    className={small}
                    disabled={busy || isPending(version.latest_run)}
                    onClick={() => void run(() => releaseApi.evaluate(token, agent.id, version.number))}
                  >
                    Run evaluation
                  </GlassButton>
                )}
                {can("release_agents") && !version.live && (
                  <>
                    {version.status !== "approved" && (
                      <GlassButton className={small} disabled={busy} onClick={() => void act(version, "approve")}>
                        Approve
                      </GlassButton>
                    )}
                    {version.published_before ? (
                      <GlassButton className={small} disabled={busy} onClick={() => void act(version, "rollback")}>
                        Roll back to this
                      </GlassButton>
                    ) : (
                      <GlassButton tone="t3" className={small} disabled={busy} onClick={() => void act(version, "publish")}>
                        Publish
                      </GlassButton>
                    )}
                  </>
                )}
              </div>
            </div>
            <p className="mt-1.5 font-mono text-[11.5px] text-fog-2">
              {version.config_hash.slice(0, 12)} · submitted {when(version.created_at)} by {version.submitted_by ?? "unknown"}
              {version.approved_by && ` · approved by ${version.approved_by} ${when(version.approved_at)}`}
            </p>
            {shown && shown === version.latest_run?.id && (
              <div className="mt-3">
                <RunTable runId={shown} />
              </div>
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function ReleasesView({ monitoring }: { monitoring: Monitoring }) {
  return (
    <Panel
      title="Releases and monitoring"
      aside={monitoring.tracing_enabled ? `Langfuse: ${monitoring.langfuse_host}` : "Langfuse tracing is off"}
      className="mx-auto h-full max-w-5xl"
    >
      <p className="mb-4 text-[12.5px] text-fog">
        Live traffic only; Evaluation Run and Playground Sandboxes are excluded.
        {monitoring.tracing_enabled && " Filter traces by the tags agent:<agent id> and version:<n>."}
      </p>
      {monitoring.windows.length === 0 ? (
        <p className="text-sm text-fog">No releases yet.</p>
      ) : (
        <div className="overflow-x-auto rounded-xl shadow-[inset_0_0_0_0.5px_rgb(255_255_255/0.08)]">
          <table className="w-full text-left text-[12.5px]">
            <thead className="text-fog">
              <tr>
                {["Release", "By", "Since", "Conversations", "Turns", "Errors", "p50", "p95", "Tokens/Turn", "Leads", "Escalations"].map((heading) => (
                  <th key={heading} className="px-3 py-2.5 font-medium">
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="tnum text-mist">
              {monitoring.windows.map(({ release, metrics }) => (
                <tr key={release.id} className="border-t border-white/5">
                  <td className="px-3 py-2.5">
                    <span className="font-mono font-semibold text-snow">v{release.version}</span>{" "}
                    {release.action === "publish" ? "published" : "rolled back"}
                    {release.reason && <span className="block text-fog-2">{release.reason}</span>}
                  </td>
                  <td className="px-3 py-2.5">{release.actor}</td>
                  <td className="px-3 py-2.5 text-fog">{when(release.created_at)}</td>
                  <td className="px-3 py-2.5">{metrics.conversations}</td>
                  <td className="px-3 py-2.5">{metrics.turns}</td>
                  <td className="px-3 py-2.5">{pct(metrics.error_rate)}</td>
                  <td className="px-3 py-2.5">{ms(metrics.p50_latency_ms)}</td>
                  <td className="px-3 py-2.5">{ms(metrics.p95_latency_ms)}</td>
                  <td className="px-3 py-2.5">{metrics.avg_tokens === null ? "–" : Math.round(metrics.avg_tokens)}</td>
                  <td className="px-3 py-2.5">{metrics.leads}</td>
                  <td className="px-3 py-2.5">{metrics.escalations}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

export function NewAgentStudio() {
  const builder = useBuilder(null, () => undefined);
  return (
    <Frame title="New Agent" actions={<GlassButton onClick={() => history.back()}><Back />Back</GlassButton>}>
      <div className="grid min-h-0 grid-cols-[minmax(320px,440px)_minmax(0,1fr)] gap-2 px-2 pb-2">
        <BuilderColumn builder={builder} creating />
        <Panel title="Proposed Draft" aside="Nothing is created until you confirm">
          {builder.proposal ? (
            <ProposalDiff builder={builder} creating />
          ) : (
            <p className="text-sm leading-relaxed text-fog">
              The builder proposes a Draft from the Catalog. Its fields appear here as a diff before you create the Agent.
            </p>
          )}
        </Panel>
      </div>
    </Frame>
  );
}
