import { type FormEvent, useState } from "react";

import { ApiError } from "../api/http";
import type { Consent, ConsentChoice } from "../api/public";
import { GlassButton } from "../design/Glass";

type Props = { consent: Consent; disabled: boolean; onDecide: (choice: ConsentChoice) => Promise<void> };

export function ConsentCard({ consent, disabled, onDecide }: Props) {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (consent.status === "given") {
    return <p className="rise mb-8 text-sm text-ink-3 dark:text-fog">You agreed to be contacted by email.</p>;
  }
  if (consent.status === "declined") {
    return (
      <p className="rise mb-8 text-sm text-ink-3 dark:text-fog">You chose not to share your email. Ask me anything else.</p>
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
      className="mb-8 rounded-[20px] bg-white p-3.5 pl-5 shadow-[0_0_0_1px_rgb(0_0_0/0.06),0_1px_2px_rgb(0_0_0/0.03)] dark:bg-raised dark:shadow-[inset_0_0_0_0.5px_rgb(255_255_255/0.08)]"
    >
      <p className="text-[14.5px] leading-[1.45] text-[#3a3a40] dark:text-mist">{consent.text}</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor="consent-email">
          Email
        </label>
        <input
          id="consent-email"
          type="email"
          required
          autoComplete="email"
          placeholder="you@company.com"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          disabled={locked}
          className="h-10 min-w-52 flex-1 rounded-full bg-black/[0.04] px-4 text-sm outline-none placeholder:text-ink-3 focus:bg-black/[0.06] focus:shadow-[inset_0_0_0_1px_rgb(0_0_0/0.15)] dark:bg-white/[0.05] dark:text-snow dark:placeholder:text-fog-2"
        />
        <GlassButton disabled={locked} onClick={() => void decide({ decision: "declined" })}>
          No thanks
        </GlassButton>
        <GlassButton type="submit" tone="ink" disabled={locked || !email.trim()}>
          Share my email
        </GlassButton>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-alert dark:text-rose-text">
          {error}
        </p>
      )}
    </form>
  );
}
