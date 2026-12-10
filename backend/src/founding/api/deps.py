"""FastAPI dependencies shared by routers: the current Principal and the Turn runtime."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from founding.core.identity import InvalidToken, Principal, verify_visitor_token
from founding.harness.runtime import TurnRuntime

_bearer = HTTPBearer(auto_error=False)


def visitor_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing visitor token")
    try:
        return verify_visitor_token(credentials.credentials)
    except InvalidToken as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid visitor token") from error


def turn_runtime(request: Request) -> TurnRuntime:
    runtime: TurnRuntime = request.app.state.runtime
    return runtime


VisitorDep = Annotated[Principal, Depends(visitor_principal)]
RuntimeDep = Annotated[TurnRuntime, Depends(turn_runtime)]
