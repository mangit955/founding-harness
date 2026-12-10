# ADR 2: Background jobs run on Postgres with Procrastinate

Status: accepted (slice 3). This ADR covers the job-queue part of the plan's ADR 2, "Postgres as the only datastore". Data and vectors already live in Postgres.

## Context

Once a Lead is saved, someone has to write its summary, commercial intent and next action. That takes a model call of 1 to 3 seconds that can fail. It must not run inside the Visitor's Turn, and it must not be lost if a process dies halfway. Slice 4 will run evals in the background the same way.

The stack already has to run on a laptop with one `docker compose up`. Every extra service costs memory and is one more thing that can be down.

## Decision

**Procrastinate 3.12.0 (pinned), on the same Postgres.** Jobs are rows in `procrastinate_jobs`. Workers lock them with `SELECT ... FOR UPDATE SKIP LOCKED` and hear about new ones through `LISTEN/NOTIFY`, so a job starts within milliseconds without polling. We considered:

- **Celery or RQ with Redis.** These add a service and a second source of truth. They also lose a queued job when the job is written to Redis but the Lead's transaction rolls back, or the reverse.
- **arq or Dramatiq.** These also need Redis.
- **Temporal.** It's the right tool for long workflows, but it means a cluster of its own for one summary job.
- **A hand-written `jobs` table.** We'd have to rebuild locking, retries, heartbeats and periodic tasks ourselves.

**Layout.** `core/jobs.py` owns the Procrastinate app, the `JobQueue` protocol that the harness passes to Tools, and the helpers to retry stalled jobs and check worker liveness. Each app registers a `Blueprint` under a namespace (`sdr:summarize_lead`, `sdr:sweep`). The Procrastinate schema is applied by its own Alembic migration, so `alembic upgrade head` creates everything. `env.py` keeps `procrastinate_*` tables out of autogenerate. Compose runs one `worker` service (`founding worker`). Its health check is `founding worker-alive`, which looks for a worker heartbeat in the last 30 seconds.

**At-least-once delivery, idempotent steps.** A job can run twice: a retry after a timeout, or a worker that dies after writing but before acking. It can also never run, if the process dies between the Lead's commit and the `defer`. So:

- `save_lead` defers the summary *after* the Lead commits, with `queueing_lock = lead id`. A second defer for the same Lead while one is queued is a no-op.
- Each Lead has a `revision` that every upsert increments. The job reads the revision, calls the model, then writes with `WHERE revision = <seen> AND summarized_revision IS DISTINCT FROM <seen>` and sets `summarized_revision`. Two runs racing on the same revision write once. If the Lead changed meanwhile, the write matches no row, and the newer revision gets its own run. If `summarized_revision == revision`, the job skips without a model call.
- A periodic `sdr:sweep` job runs every minute. It re-queues stalled jobs (no heartbeat for 60 seconds) and re-defers any Lead left unsummarized for more than a minute, so a lost `defer` heals itself. It stops retrying a Lead after a day.
- `summarize_lead` retries up to 5 times with exponential backoff.

## Consequences

- One datastore to back up, migrate and reason about. A job and the data it reads live in the same database.
- Postgres carries the queue load. At our volume (one job per saved Lead, one sweep a minute) this is negligible. If it ever matters, a dedicated Postgres for jobs is a configuration change.
- Procrastinate needs psycopg 3, so the app uses psycopg for both SQLAlchemy and Procrastinate. There's one driver, not two.
- The sweep is the only query that reads across Orgs (`unsummarized_leads`). It returns `org_id` with each Lead, and the job filters every later read and write by that `org_id`.
- Measured on the compose stack (2026-12-10, 22 summary jobs): all succeeded on the first attempt. Each started within 10 ms of being queued and ran for 1.35 s at p50 (3.3 s max), almost all of it the model call.
