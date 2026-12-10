from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import exists, select

from founding.api.deps import (
    AgentEditorDep,
    EvalRunnerDep,
    ReleaserDep,
    RuntimeDep,
    SessionDep,
    ViewerDep,
)
from founding.api.routers.org import AgentSummaryOut
from founding.api.schemas import FromRow
from founding.apps.sdr.leads import release_counts
from founding.core.db import get_in_org
from founding.core.settings import get_settings
from founding.core.storage import LocalBlobStore
from founding.harness.agents import (
    Agent,
    AgentVersion,
    Release,
    ReleaseAction,
    VersionStatus,
    list_versions,
)
from founding.harness.evals.jobs import defer_run
from founding.harness.evals.models import EvalRun, EvalRunStatus, latest_run, list_results
from founding.harness.evals.runner import UnknownDatasetForVersion, create_run
from founding.harness.monitoring import release_windows, turn_metrics
from founding.harness.releases import (
    DraftConflict,
    ReleaseRefused,
    approve,
    get_version,
    list_releases,
    publish,
    rollback,
    save_draft,
    submit_draft,
)

router = APIRouter(prefix="/org", tags=["releases"])


class EvalRunOut(FromRow):
    id: UUID
    status: EvalRunStatus
    dataset: str
    started_by: str
    created_at: datetime
    finished_at: datetime | None
    case_count: int
    passed_count: int
    mandatory_failed: list[str]


class VersionOut(FromRow):
    number: int
    config_hash: str
    created_at: datetime
    status: VersionStatus
    submitted_by: str | None
    approved_by: str | None
    approved_at: datetime | None


class VersionRowOut(VersionOut):
    live: bool
    published_before: bool
    latest_run: EvalRunOut | None


class VersionDetailOut(VersionRowOut):
    config: dict[str, object]
    runs: list[EvalRunOut]


class AgentOut(AgentSummaryOut):
    draft_revision: int
    draft_config: dict[str, object]
    versions: list[VersionRowOut]


class EvalResultOut(FromRow):
    case_id: str
    number: int
    title: str
    category: str
    mandatory: bool
    passed: bool
    checks: list[dict[str, Any]]
    transcript: list[dict[str, Any]]
    error: str | None
    latency_ms: int
    input_tokens: int
    output_tokens: int


class EvalRunDetailOut(EvalRunOut):
    version: int
    results: list[EvalResultOut]


class DraftIn(BaseModel):
    draft_revision: int
    config: dict[str, object]


class DraftOut(BaseModel):
    draft_revision: int
    draft_config: dict[str, object]


class ReleaseIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class ReleaseOut(BaseModel):
    id: UUID
    version: int
    action: ReleaseAction
    actor: str
    reason: str | None
    created_at: datetime


class WindowMetricsOut(BaseModel):
    conversations: int
    turns: int
    failed_turns: int
    error_rate: float | None
    p50_latency_ms: float | None
    p95_latency_ms: float | None
    avg_tokens: float | None
    leads: int
    escalations: int


class ReleaseWindowOut(BaseModel):
    release: ReleaseOut
    ends_at: datetime | None
    metrics: WindowMetricsOut


class MonitoringOut(BaseModel):
    tracing_enabled: bool
    langfuse_host: str | None
    windows: list[ReleaseWindowOut]


def _refused(error: ReleaseRefused | DraftConflict | UnknownDatasetForVersion) -> HTTPException:
    code = error.code if isinstance(error, ReleaseRefused) else type(error).__name__
    message = str(error)
    if isinstance(error, UnknownDatasetForVersion):
        message = f"Version {error} has no Eval Dataset."
    return HTTPException(status.HTTP_409_CONFLICT, {"code": code, "message": message})


async def _was_published(session: SessionDep, version: AgentVersion) -> bool:
    found = await session.scalar(
        select(exists().where(Release.org_id == version.org_id, Release.version_id == version.id))
    )
    return bool(found)


async def _version_row(session: SessionDep, agent: Agent, version: AgentVersion) -> VersionRowOut:
    run = await latest_run(session, version)
    return VersionRowOut(
        **VersionOut.model_validate(version).model_dump(),
        live=agent.live_version_id == version.id,
        published_before=await _was_published(session, version),
        latest_run=EvalRunOut.model_validate(run) if run else None,
    )


async def _agent_out(session: SessionDep, agent: Agent) -> AgentOut:
    versions = await list_versions(session, agent)
    live = next((v.number for v in versions if v.id == agent.live_version_id), None)
    return AgentOut(
        id=agent.id,
        slug=agent.slug,
        name=agent.name,
        live_version=live,
        draft_revision=agent.draft_revision,
        draft_config=agent.draft_config,
        versions=[await _version_row(session, agent, v) for v in versions],
    )


def _release_out(release: Release, number: int) -> ReleaseOut:
    return ReleaseOut(
        id=release.id,
        version=number,
        action=release.action,
        actor=release.actor,
        reason=release.reason,
        created_at=release.created_at,
    )


@router.get("/agents/{agent_id}")
async def get_agent(agent_id: UUID, principal: ViewerDep, session: SessionDep) -> AgentOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    return await _agent_out(session, agent)


@router.put("/agents/{agent_id}/draft")
async def put_draft(
    agent_id: UUID,
    body: DraftIn,
    principal: AgentEditorDep,
    runtime: RuntimeDep,
    session: SessionDep,
) -> DraftOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    try:
        agent = await save_draft(session, runtime.catalog, agent, body.config, body.draft_revision)
    except (ReleaseRefused, DraftConflict) as error:
        raise _refused(error) from error
    await session.commit()
    return DraftOut(draft_revision=agent.draft_revision, draft_config=agent.draft_config)


@router.post("/agents/{agent_id}/versions", status_code=status.HTTP_201_CREATED)
async def submit(
    agent_id: UUID, principal: ReleaserDep, runtime: RuntimeDep, session: SessionDep
) -> VersionRowOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    blobs = LocalBlobStore(get_settings().blob_dir)
    try:
        version = await submit_draft(session, runtime.catalog, blobs, agent, principal.name)
    except ReleaseRefused as error:
        raise _refused(error) from error
    await session.commit()
    return await _version_row(session, agent, version)


@router.get("/agents/{agent_id}/versions/{number}")
async def get_agent_version(
    agent_id: UUID, number: int, principal: ViewerDep, session: SessionDep
) -> VersionDetailOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    version = await get_version(session, agent, number)
    runs = await session.scalars(
        select(EvalRun)
        .where(EvalRun.org_id == agent.org_id, EvalRun.version_id == version.id)
        .order_by(EvalRun.created_at.desc())
    )
    row = await _version_row(session, agent, version)
    return VersionDetailOut(
        **row.model_dump(),
        config=version.config,
        runs=[EvalRunOut.model_validate(run) for run in runs],
    )


@router.post("/agents/{agent_id}/versions/{number}/eval-runs", status_code=status.HTTP_202_ACCEPTED)
async def start_eval_run(
    agent_id: UUID, number: int, principal: EvalRunnerDep, runtime: RuntimeDep, session: SessionDep
) -> EvalRunOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    version = await get_version(session, agent, number)
    try:
        run = await create_run(session, version, principal.name)
    except UnknownDatasetForVersion as error:
        raise _refused(error) from error
    await session.commit()
    await defer_run(runtime.jobs, run.org_id, run.id)
    return EvalRunOut.model_validate(run)


@router.get("/eval-runs/{run_id}")
async def get_eval_run(run_id: UUID, principal: ViewerDep, session: SessionDep) -> EvalRunDetailOut:
    run = await get_in_org(session, EvalRun, principal.org_id, run_id)
    version = await session.get_one(AgentVersion, run.version_id)
    results = await list_results(session, run)
    return EvalRunDetailOut(
        **EvalRunOut.model_validate(run).model_dump(),
        version=version.number,
        results=[EvalResultOut.model_validate(result) for result in results],
    )


@router.post("/agents/{agent_id}/versions/{number}/approve")
async def approve_version(
    agent_id: UUID, number: int, principal: ReleaserDep, session: SessionDep
) -> VersionRowOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    version = await get_version(session, agent, number)
    try:
        await approve(session, agent, version, principal.name)
    except ReleaseRefused as error:
        raise _refused(error) from error
    await session.commit()
    return await _version_row(session, agent, version)


@router.post("/agents/{agent_id}/versions/{number}/publish")
async def publish_version(
    agent_id: UUID, number: int, body: ReleaseIn, principal: ReleaserDep, session: SessionDep
) -> ReleaseOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    version = await get_version(session, agent, number)
    try:
        release = await publish(session, agent, version, principal.name, body.reason)
    except ReleaseRefused as error:
        raise _refused(error) from error
    await session.commit()
    return _release_out(release, version.number)


@router.post("/agents/{agent_id}/versions/{number}/rollback")
async def rollback_to_version(
    agent_id: UUID, number: int, body: ReleaseIn, principal: ReleaserDep, session: SessionDep
) -> ReleaseOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    version = await get_version(session, agent, number)
    try:
        release = await rollback(session, agent, version, principal.name, body.reason)
    except ReleaseRefused as error:
        raise _refused(error) from error
    await session.commit()
    return _release_out(release, version.number)


@router.get("/agents/{agent_id}/releases")
async def get_releases(
    agent_id: UUID, principal: ViewerDep, session: SessionDep
) -> list[ReleaseOut]:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    return [
        _release_out(release, number) for release, number in await list_releases(session, agent)
    ]


@router.get("/agents/{agent_id}/monitoring")
async def get_monitoring(
    agent_id: UUID, principal: ViewerDep, session: SessionDep
) -> MonitoringOut:
    agent = await get_in_org(session, Agent, principal.org_id, agent_id)
    settings = get_settings()
    windows = []
    for window in await release_windows(session, agent):
        metrics = await turn_metrics(session, agent.org_id, window)
        leads, escalations = await release_counts(session, agent.org_id, window)
        windows.append(
            ReleaseWindowOut(
                release=_release_out(window.release, window.version_number),
                ends_at=window.ends_at,
                metrics=WindowMetricsOut(
                    conversations=metrics.conversations,
                    turns=metrics.turns,
                    failed_turns=metrics.failed_turns,
                    error_rate=metrics.error_rate,
                    p50_latency_ms=metrics.p50_latency_ms,
                    p95_latency_ms=metrics.p95_latency_ms,
                    avg_tokens=metrics.avg_tokens,
                    leads=leads,
                    escalations=escalations,
                ),
            )
        )
    tracing = settings.tracing_configured
    return MonitoringOut(
        tracing_enabled=tracing,
        langfuse_host=settings.langfuse_host if tracing else None,
        windows=windows,
    )
