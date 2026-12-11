import { type ReactNode, useCallback, useEffect, useState } from "react";

import { ApiError } from "../api/http";

export type Loaded<T> =
  | { phase: "loading" }
  | { phase: "failed"; message: string }
  | { phase: "ready"; data: T };

export function failure(error: unknown): string {
  if (error instanceof ApiError && error.status === 403) return "Your account has no access to this.";
  if (error instanceof ApiError && error.status === 404) return "Not found in your Org.";
  return error instanceof Error ? error.message : "Something went wrong.";
}

export function useLoad<T>(load: () => Promise<T>): { state: Loaded<T>; reload: () => void } {
  const [state, setState] = useState<Loaded<T>>({ phase: "loading" });
  const [round, setRound] = useState(0);

  useEffect(() => {
    let live = true;
    load().then(
      (data) => live && setState({ phase: "ready", data }),
      (error: unknown) => live && setState({ phase: "failed", message: failure(error) }),
    );
    return () => {
      live = false;
    };
  }, [load, round]);

  return { state, reload: useCallback(() => setRound((n) => n + 1), []) };
}

export function Loading<T>({ state, children }: { state: Loaded<T>; children: (data: T) => ReactNode }) {
  if (state.phase === "loading") {
    return (
      <p className="text-sm text-ink-3 dark:text-fog">
        <span className="shimmer">Loading…</span>
      </p>
    );
  }
  if (state.phase === "failed") {
    return (
      <p role="alert" className="text-sm text-alert dark:text-rose-text">
        {state.message}
      </p>
    );
  }
  return <>{children(state.data)}</>;
}

export function PageTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-center gap-3">
      <h1 className="display flex-1 text-[26px] font-semibold">{children}</h1>
      {aside}
    </div>
  );
}

export function Section({ title, empty, children }: { title: string; empty: boolean; children: ReactNode }) {
  return (
    <section className="rise">
      <h2 className="mb-1.5 text-[15px] font-semibold tracking-[-0.01em]">{title}</h2>
      {empty ? (
        <p className="border-t border-line py-3 text-sm text-ink-3">None yet.</p>
      ) : (
        <ul className="border-t border-line">{children}</ul>
      )}
    </section>
  );
}

export function Row({ primary, secondary, children }: { primary: ReactNode; secondary: string; children: ReactNode }) {
  return (
    <li className="flex min-h-[52px] items-center justify-between gap-4 border-b border-line-soft py-2.5 text-sm transition-colors last:border-0 hover:bg-paper">
      <span className="min-w-0">
        <span className="font-medium">{primary}</span>
        <span className="ml-2 text-ink-3">{secondary}</span>
      </span>
      <span className="shrink-0 text-ink-2">{children}</span>
    </li>
  );
}

export function Field({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="grid grid-cols-3 gap-2 border-b border-line-soft py-2.5 text-sm last:border-0">
      <dt className="text-ink-3">{label}</dt>
      <dd className="col-span-2 whitespace-pre-wrap">{value ?? <span className="text-ink-4">unknown</span>}</dd>
    </div>
  );
}

export function Centered({ children }: { children: ReactNode }) {
  return <main className="mx-auto max-w-md px-4 py-24 text-center text-ink-2">{children}</main>;
}

export const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : null);

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

export function ago(iso: string, now = Date.now()): string {
  const elapsed = Math.max(0, now - new Date(iso).getTime());
  if (elapsed < HOUR) return `${Math.max(1, Math.floor(elapsed / MINUTE))}m`;
  if (elapsed < DAY) return `${Math.floor(elapsed / HOUR)}h`;
  return `${Math.floor(elapsed / DAY)}d`;
}

export const label = (value: string | null) => (value ? value.replaceAll("_", " ") : null);

export const ms = (value: number | null) => (value === null ? "–" : `${(value / 1000).toFixed(1)} s`);

export const pct = (value: number | null) => (value === null ? "–" : `${(value * 100).toFixed(0)}%`);

export function useAction(onDone: () => void) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (action: () => Promise<unknown>) => {
    setError(null);
    setBusy(true);
    try {
      await action();
      onDone();
      return true;
    } catch (reason) {
      setError(failure(reason));
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { error, busy, run };
}

export function ErrorLine({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <p role="alert" className="rise rounded-xl bg-alert/8 px-4 py-2.5 text-sm text-alert dark:bg-rose/12 dark:text-rose-text">
      {error}
    </p>
  );
}

const button = "glass press inline-flex h-10 items-center justify-center gap-2 rounded-full px-4 text-[13.5px] font-medium";
export const primary = `${button} glass-ink`;
export const secondary = button;
export const link =
  "font-medium text-ink underline decoration-ink-4 underline-offset-4 transition-colors hover:decoration-ink dark:text-snow dark:decoration-fog-3 dark:hover:decoration-snow";
