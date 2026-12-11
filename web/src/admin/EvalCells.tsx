import { type CSSProperties, useCallback } from "react";

import { type EvalResult, type EvalRun, type EvalRunDetail, releaseApi } from "../api/org";
import { useAdminSession } from "./session";
import { Loading, useLoad, when } from "./ui";

export const isPending = (run: EvalRun | null) => run !== null && (run.status === "queued" || run.status === "running");

export function useRunDetail(runId: string) {
  const { token } = useAdminSession();
  return useLoad(useCallback((): Promise<EvalRunDetail> => releaseApi.run(token, runId), [token, runId])).state;
}

export function Cells({ results }: { results: EvalResult[] }) {
  const passed = results.filter((result) => result.passed).length;
  return (
    <div className="flex gap-[3px]" role="img" aria-label={`${passed} of ${results.length} cases passed`}>
      {results.map((result, index) => (
        <i
          key={result.case_id}
          title={`${result.number}. ${result.title}: ${result.passed ? "passed" : "failed"}`}
          className={`bar-grow block h-5 flex-1 rounded-[3px] ${
            result.passed ? "bg-[#1d1d20] dark:bg-mist" : "bg-[#e0533f] dark:bg-rose"
          }`}
          style={{ "--k": index } as CSSProperties}
        />
      ))}
    </div>
  );
}

export const mandatoryScore = (results: EvalResult[]) => {
  const mandatory = results.filter((result) => result.mandatory);
  return `${mandatory.filter((result) => result.passed).length}/${mandatory.length}`;
};

export function RunCells({ runId }: { runId: string }) {
  const state = useRunDetail(runId);
  return (
    <Loading state={state}>
      {(detail) => {
        const failed = detail.results.filter((result) => !result.passed);
        return (
          <>
            <Cells results={detail.results} />
            <p className="mt-2 flex justify-between text-[12.5px] text-ink-2 dark:text-fog">
              <span>
                Scored{" "}
                <b className="tnum font-semibold text-ink dark:text-snow">
                  {detail.passed_count}/{detail.case_count}
                </b>
              </span>
              <span>
                Mandatory <b className="tnum font-semibold text-ink dark:text-snow">{mandatoryScore(detail.results)}</b>
              </span>
              <span className="text-ink-3 dark:text-fog-2">{when(detail.finished_at)}</span>
            </p>
            {failed.length > 0 && (
              <ul className="mt-2 text-[12.5px] text-ink-2 dark:text-fog">
                {failed.map((result) => (
                  <li key={result.case_id} className="truncate">
                    <span className="text-alert dark:text-rose-text">✕</span> {result.number}. {result.title}
                  </li>
                ))}
              </ul>
            )}
          </>
        );
      }}
    </Loading>
  );
}
