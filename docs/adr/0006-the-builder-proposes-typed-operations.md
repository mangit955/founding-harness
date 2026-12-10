# ADR 6: The builder proposes typed operations, never code or config

Status: accepted (slice 5).

## Context

The brief asks for a Studio where an Admin describes an Agent in plain language and gets a structured configuration, then changes it by conversation. It also says the builder "must select from approved capabilities, not generate and execute arbitrary code". A model that writes the whole config, or code, can invent a tool id, drop a field it was not asked about, or produce something no one reviewed. The Admin needs to see exactly what will change before it changes.

## Decision

**The builder's only output is a `BuilderProposal { reply, operations[] }`.** `operations` is a closed, discriminated union of 13 typed edits: `set_name`, `set_description`, `set_instructions`, `set_model`, `add_skill`/`remove_skill`, `add_tool`/`remove_tool`, `attach_knowledge`/`detach_knowledge`, `set_policy` (one Execution Policy field), `set_intents` and `set_eval_dataset`. An operation outside the union does not parse. `set_eval_dataset` is not in the original plan; it is there so a Draft built in the Studio can go through the slice-4 Evaluation Run without hand-editing JSON.

**Validation, not trust, keeps ids honest.** The server applies the operations to a copy of the Draft and runs the same validation as Save Draft and Submit: the `AgentConfig` schema and bounds, the Catalog (model, tools, skills and the tools each skill needs), the Org's Knowledge Sources, and the Eval Datasets in `content/evals` (Save Draft checks datasets too, since this slice). A new Agent must also set its own name, instructions and intents. If the result is invalid, the builder gets the error and the list of valid ids, and tries again inside the same run (up to 2 retries). If it still fails, the Admin gets a 502 that names the problem, and nothing is saved.

**Nothing is saved until Apply.** A proposal returns the operations, the resulting config and a field-by-field diff against the Draft. Apply sends the operations back with the `draft_revision` the proposal was made against. The server re-applies them to the current Draft and saves only if that revision is still current under the row lock, so a stale revision gets a 409 and the server never saves a config the client built. "Create from description" works the same way: the operations are applied to a fixed starter config, and Apply creates a new Agent with only a Draft.

**One structured-output call, not the Turn runtime.** The builder is one PydanticAI run with `output_type=BuilderProposal` and no tools, through the same `core.inference` model factory, `UsageLimits` (5 requests, 80k tokens), a 60 s timeout, a 4,000-token output cap and the same Langfuse tracer (trace name `builder`, tag `studio`). It is not a Turn and writes no `turns` row.

## Consequences

- The builder can only express what the union expresses. A new kind of edit, such as editing a single paragraph of the instructions, needs a new operation type, its apply case and a test. `test_every_operation_type_is_covered` fails if an operation has no test.
- The model often gets a new Agent right only on the second or third call: `gemini-2.5-flash-lite` usually leaves out a skill's required tools or the new-Agent fields at first, and the validator sends it back. That costs latency (about 4 s instead of 2 s) but never correctness.
- The output cap matters. Without it, `gemini-2.5-flash-lite` and `gpt-oss-120b` each timed out at 60 s on the example sentence during development. With a 2,500-token cap the same request returned 346 output tokens in 2.3 s.
- The JSON editor remains as an escape hatch. It saves a whole config, but through the same validation.
- Tests: `tests/unit/test_studio_operations.py` (every operation applies and re-validates, invalid and impossible operations are refused with the reason) and `tests/integration/test_studio.py` (the builder retries an unknown id, proposals save nothing, stale revision 409, Analyst 403, cross-org 404).
