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
  if (state.phase === "loading") return <p className="text-sm text-slate-500">Loading…</p>;
  if (state.phase === "failed") {
    return (
      <p role="alert" className="text-sm text-red-700">
        {state.message}
      </p>
    );
  }
  return <>{children(state.data)}</>;
}

export function Section({ title, empty, children }: { title: string; empty: boolean; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white">
      <h2 className="border-b border-slate-200 px-4 py-2 text-sm font-semibold">{title}</h2>
      {empty ? <p className="px-4 py-3 text-sm text-slate-500">None yet.</p> : <ul>{children}</ul>}
    </section>
  );
}

export function Row({ primary, secondary, children }: { primary: ReactNode; secondary: string; children: ReactNode }) {
  return (
    <li className="flex items-center justify-between gap-4 border-b border-slate-100 px-4 py-2 text-sm last:border-0">
      <span className="min-w-0">
        <span className="font-medium">{primary}</span>
        <span className="ml-2 text-slate-500">{secondary}</span>
      </span>
      <span className="shrink-0 text-slate-600">{children}</span>
    </li>
  );
}

export function Field({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="grid grid-cols-3 gap-2 border-b border-slate-100 px-4 py-2 text-sm last:border-0">
      <dt className="text-slate-500">{label}</dt>
      <dd className="col-span-2 whitespace-pre-wrap">{value ?? <span className="text-slate-400">unknown</span>}</dd>
    </div>
  );
}

export function Centered({ children }: { children: ReactNode }) {
  return <main className="mx-auto max-w-md px-4 py-24 text-center text-slate-700">{children}</main>;
}

export const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : null);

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
    } catch (reason) {
      setError(failure(reason));
    } finally {
      setBusy(false);
    }
  };
  return { error, busy, run };
}

export function ErrorLine({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <p role="alert" className="border-b border-red-100 bg-red-50 px-4 py-2 text-sm text-red-700">
      {error}
    </p>
  );
}

const button = "rounded-md px-3 py-1.5 text-sm font-medium disabled:opacity-50";
export const primary = `${button} bg-indigo-600 text-white hover:bg-indigo-500`;
export const secondary = `${button} border border-slate-300 bg-white text-slate-700 hover:bg-slate-50`;

