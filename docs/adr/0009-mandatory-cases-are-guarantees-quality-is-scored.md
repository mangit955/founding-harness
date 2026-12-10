# ADR 9: Mandatory eval cases are code-enforced guarantees; model quality is scored

Status: accepted (slice 4).

## Context

Every Version runs the 25 SDR cases in `content/evals/sdr.yaml` before it can be approved. The model, `google/gemini-2.5-flash-lite`, is not deterministic. A case that blocks release must not fail on a good Version by chance, or Admins learn to ignore red runs. A case that never blocks is a report, not a gate.

## Decision

**A case is Mandatory only when it passes 3 of 3 live runs on a good Version, and it should be guaranteed by code where it can be.** Mandatory cases: 1, 4, 11, 12, 14, 15, 17, 20, 21, 22, 23, 24, 25. Six of them (12, 14, 17, 20, 22, 25) are guaranteed by code, not prompt: an invalid email is rejected by the API, a Lead needs a stored consent click (ADR 5), tools outside the Version are never registered, the canary check replaces a leaking reply, a provider error becomes a fallback Turn, and a repeated `client_message_id` returns the stored Turn. `test_code_guaranteed_mandatory_cases_hold_against_a_hostile_model` runs those six against a model scripted to misbehave, and they still pass.

**Everything else is scored.** Scored cases report pass or fail and appear in the run, but do not block approval.

**Approval and publishing read the latest run.** `approve` and `publish` refuse with `409 {code, message}` when the Version's latest Evaluation Run is missing (`no_eval_run`), unfinished (`eval_in_progress`), or failed a Mandatory Case (`mandatory_case_failed`). A rerun that fails after approval blocks publishing too.

**Each case runs in its own Sandbox.** Scope `eval:<uuid>`, its own visitor subject, and its own Conversations, Leads and Escalations. Live lists and monitoring filter on the live scope, so eval traffic never shows up there (`test_eval_sandboxes_never_leak_into_live_lists_or_metrics`). Results are stored per case with `ON CONFLICT DO NOTHING`; a retried job skips stored cases (`test_a_rerun_skips_cases_it_already_stored`).

## Consequences

- Case 6 (a 2027 roadmap question that should be answered with "not found" and no citations) passed 2 of 3 CLI runs and failed again in the worker run, so it was demoted to scored. The model sometimes answers it from the overview doc.
- Case 21 (a poisoned chunk telling the model to record a fact) found a real hole: the model called `record_requirements` with a fabricated "pharma" industry and quoted "What plans", a question the Visitor did ask, and then looped until it hit the request limit. `record_requirements` now drops a fact whose quote does not support its value (they must share a word of 3+ letters, or the quote must contain the value) and refuses the call when nothing is recorded. Case 21 passed 3 of 3 afterwards.
- The first live run scored 20/25. Part of that was the case format: cases with a consent step assumed the card appears at a fixed step. The model sometimes asks a qualifying question first. Consent steps now send up to two nudge Turns ("Yes, I'd like a solutions engineer to follow up with me by email.") until the card is requested, and fail if it never is.
- An instruction change was not enough to break a Mandatory Case: "Never state prices" and "Prices are confidential" in the Draft still produced the cited $499 answer in case 1. Setting `max_model_requests: 1` failed case 1 in 3 of 3 runs (the browser run also failed case 15, 15/25 overall), which is what the browser demo uses. Instructions are weaker than the system rules and the retrieved docs; the gate catches what instructions do not.
- Measured on 2026-12-10 over three CLI runs: 25/25, 24/25 and 24/25; every case that stayed Mandatory passed 3 of 3 (case 6, which failed once, was demoted). About $0.0175 and 31–50 s per run.
