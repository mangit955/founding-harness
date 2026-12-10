from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from founding.core.db import session_scope
from founding.core.identity import (
    AccessDenied,
    IdentityProviderUnavailable,
    InvalidToken,
    Permission,
    Principal,
    StaffTokenVerifier,
    verify_visitor_token,
)
from founding.harness.runtime import TurnRuntime

_bearer = HTTPBearer(auto_error=False)
BearerDep = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
_CHALLENGE = {"WWW-Authenticate": "Bearer"}


def visitor_principal(credentials: BearerDep) -> Principal:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing visitor token", _CHALLENGE)
    try:
        return verify_visitor_token(credentials.credentials)
    except InvalidToken as error:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "invalid visitor token", _CHALLENGE
        ) from error


def staff_principal(request: Request, credentials: BearerDep) -> Principal:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing token", _CHALLENGE)
    verifier: StaffTokenVerifier = request.app.state.staff_verifier
    try:
        return verifier.verify(credentials.credentials)
    except InvalidToken as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token", _CHALLENGE) from error
    except IdentityProviderUnavailable as error:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "the identity provider is unreachable"
        ) from error


StaffDep = Annotated[Principal, Depends(staff_principal)]


def require(permission: Permission) -> Callable[[Principal], Awaitable[Principal]]:
    async def check(principal: StaffDep) -> Principal:
        if not principal.can(permission):
            raise AccessDenied(f"the {principal.kind} role lacks the {permission} permission")
        return principal

    return check


def turn_runtime(request: Request) -> TurnRuntime:
    runtime: TurnRuntime = request.app.state.runtime
    return runtime


SessionDep = Annotated[AsyncSession, Depends(session_scope)]
VisitorDep = Annotated[Principal, Depends(visitor_principal)]
ViewerDep = Annotated[Principal, Depends(require("view"))]
KnowledgeIngesterDep = Annotated[Principal, Depends(require("ingest_knowledge"))]
EscalationHandlerDep = Annotated[Principal, Depends(require("handle_escalations"))]
AgentEditorDep = Annotated[Principal, Depends(require("edit_agents"))]
ReleaserDep = Annotated[Principal, Depends(require("release_agents"))]
EvalRunnerDep = Annotated[Principal, Depends(require("run_evals"))]
RuntimeDep = Annotated[TurnRuntime, Depends(turn_runtime)]
