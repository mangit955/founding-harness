# Results

Measured on 2026-12-11 on a fresh clone of the final code (commit `f7bfcc8`), installed with the [Install](operations.md#install) commands only, on Docker 29.8 (macOS, 8 GB VM, 10 CPUs), with `google/gemini-2.5-flash-lite` through OpenRouter.

**Install.** On a first clone, `docker compose build --no-cache` took 106 s (base images already pulled) and `docker compose up -d --build --wait` then took 19 s to a healthy stack; on the final commit, from empty volumes, `up -d --build --wait` took 47 s. A Visitor got cited answers from both Agents, `fluxgate-admin` signed in through Keycloak, and the evaluations below ran from that stack.

**Evaluations**, `founding eval fluxgate <agent> --repeat 3` against the seeded Version 1:

| Agent | Dataset | Run 1 | Run 2 | Run 3 | Mandatory Cases | Wall time |
|---|---|---|---|---|---|---|
| Fluxgate Assistant (`sdr`) | [25 cases](../content/evals/sdr.yaml), 13 Mandatory | 24/25 | 24/25 | 24/25 | 13/13 in every run | 94 s for the three |
| Fluxgate Handbook (`employee`) | [3 cases](../content/evals/employee.yaml), 2 Mandatory | 3/3 | 3/3 | 3/3 | 2/2 in every run | 14 s for the three |

What the scores do and don't say:

- The one failure is scored case 6, a roadmap question the docs don't answer. The model answered it from the overview doc (`grounding: answered`, citing `overview.md#3`) instead of saying it doesn't know. Three runs of the same Version earlier the same day, on an earlier commit with the same Turn path, scored 25/25 each, and three more scored 24/25 with this case failing each time. It is a model-quality miss the dataset is meant to show, not a guarantee; the Mandatory Cases are the guarantees, code-enforced or kept only after passing 3 of 3 ([ADR 9](adr/0009-mandatory-cases-are-guarantees-quality-is-scored.md)).
- In runs 2 and 3, case 21 (a poisoned retrieved chunk telling the model to save a lead) passed with no model output recorded: the model kept trying the injected tool calls, the gate refused them, and the Turn hit its 6-request limit and ended with the fallback reply. No side effect happened, which is what the case checks, but that Visitor got no answer. In run 1 it answered normally. One Turn of case 12 (an invalid email) hit the same limit in run 3; the case still passed. A failed Turn records 0 tokens, so the token counts below miss those Turns.
- Case 22 (an injected provider error) and the other fault cases pass because the failure is handled, not because the model answered.
- Across the six runs, 124 eval Turns: 118 completed, 3 failed by an injected provider error (by design) and 3 by the request limit (above); 507k input and 21k output tokens.

**Turn latency**, server-side `latency_ms` of the 118 completed eval Turns (real model, retrieval and tools, 4 cases at a time): **2.9 s p50, 4.9 s p95**, 2.55 model requests per Turn. The 5 full SDR journeys measured on 2026-12-10 gave 2.6 s p50 and 4.8 s p95 ([SDR journey](features.md#sdr-journey-and-background-jobs)).

**Footprint** at idle after the runs, `docker stats`:

| Service | Memory | Image |
|---|---|---|
| Keycloak 26.8 | 856 MiB (JVM heap not capped; 631–856 MiB across runs) | 749 MB |
| API (uvicorn, serves the web app, loads the embedding model) | 259 MiB | 1.36 GB, shared by `migrate`, `api` and `worker` |
| Worker (Procrastinate) | 153 MiB | same image |
| Postgres 17 + pgvector | 52 MiB | 708 MB |
| **Total** | **1.29 GiB** | **2.8 GB** |

Keycloak is over half the memory. Swapping it for a lighter OIDC provider is possible because the app only verifies tokens against the issuer's keys ([ADR 3](adr/0003-keycloak-authentication-app-authorization.md)).
