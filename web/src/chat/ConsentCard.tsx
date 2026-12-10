import { type FormEvent, useState } from "react";

import { ApiError } from "../api/http";
import type { Consent, ConsentChoice } from "../api/public";

type Props = { consent: Consent; disabled: boolean; onDecide: (choice: ConsentChoice) => Promise<void> };

export function ConsentCard({ consent, disabled, onDecide }: Props) {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (consent.status === "given") {
    return <p className="self-start text-sm text-slate-500">You agreed to be contacted by email.</p>;
  }
  if (consent.status === "declined") {
    return (
      <p className="self-start text-sm text-slate-500">
        You chose not to share your email. Ask me anything else.
      </p>
    );
  }

  async function decide(choice: ConsentChoice) {
    setBusy(true);
    setError(null);
    try {
      await onDecide(choice);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  function agree(event: FormEvent) {
    event.preventDefault();
    const trimmed = email.trim();
    if (trimmed) void decide({ decision: "given", email: trimmed });
  }

  const locked = busy || disabled;
  return (
    <form
      onSubmit={agree}
      aria-label="Consent to be contacted"
      className="self-start w-full max-w-prose rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm"
    >
      <p className="text-slate-800">{consent.text}</p>
      <label className="mt-3 block text-slate-600" htmlFor="consent-email">
        Email
      </label>
      <input
        id="consent-email"
        type="email"
        required
        autoComplete="email"
        value={email}
        onChange={(event) => setEmail(event.target.value)}
        disabled={locked}
        className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 focus:border-indigo-500 focus:outline-none"
      />
      {error && (
        <p role="alert" className="mt-2 text-red-700">
          {error}
        </p>
      )}
      <div className="mt-3 flex gap-2">
        <button
          type="submit"
          disabled={locked || !email.trim()}
          className="rounded-lg bg-indigo-600 px-3 py-1.5 font-medium text-white disabled:opacity-40"
        >
          I agree, share my email
        </button>
        <button
          type="button"
          disabled={locked}
          onClick={() => void decide({ decision: "declined" })}
          className="rounded-lg px-3 py-1.5 text-slate-700 hover:bg-indigo-100 disabled:opacity-40"
        >
          No thanks
        </button>
      </div>
    </form>
  );
}
