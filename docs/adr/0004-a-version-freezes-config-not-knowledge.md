# ADR 4: A Version freezes config, not knowledge content

Status: accepted (slice 4).

## Context

An Admin edits an Agent's Draft (instructions, tools, Execution Policy, knowledge sources) and ships it as a Version. A release has to be repeatable: what was evaluated is what goes live, and a rollback must bring back exactly what ran before. Knowledge documents change on their own schedule, through ingestion, and are shared by every Version of every Agent in the Org.

## Decision

**A Version is the frozen, validated config.** Submitting the Draft validates it (schema, Catalog tools, knowledge sources that exist in the Org), then stores it as an immutable `agent_versions` row with a `config_hash` (SHA-256 of the canonical JSON) and an export at `versions/{org}/{agent}/{n}.json` in the blob store. Submitting a Draft whose hash matches an existing Version returns that Version instead of creating a new one.

**Knowledge is referenced, not copied.** A Version names its knowledge sources; retrieval reads their current chunks at Turn time.

**Status moves one way, and releases are an append-only log.** `candidate → passed | failed → approved`. The live pointer is `agents.live_version_id`; every publish and rollback writes exactly one `releases` row (actor, reason, time) in the same transaction that moves it. Rollback is allowed only to a Version that has a `publish` row, so a Version that never went live cannot be reached by "rolling back". The seed no longer publishes over a live Version: it updates the Draft and `founding release` ships it.

## Consequences

- Rolling back restores the exact instructions, tools and limits that were live; it does not restore old document content. Re-ingesting a document changes answers for every Version at once. An Evaluation Run is therefore evidence about a config against the knowledge at the time of the run; the run stores when it started and finished, so its results can be read against the knowledge as it was then.
- Freezing knowledge per Version would mean snapshotting chunks and embeddings per release, which costs storage and makes "fix a typo in the pricing page" a release. That is the wrong trade for a support agent whose docs should be current.
- Same-hash dedupe showed up in the browser demo: putting `max_model_requests` back to its live value and submitting returned Version 1, not a new Version 3.
- Tests: `test_submitting_the_same_draft_twice_returns_the_same_version`, `test_rollback_only_to_a_previously_published_version`, `test_each_release_writes_exactly_one_releases_row`, `test_seeding_a_changed_config_updates_the_draft_and_never_publishes`.
