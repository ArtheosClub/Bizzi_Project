"""HTTP admission and transport mapping for the bounded Task journey."""

import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy import Engine
from starlette.concurrency import run_in_threadpool

from app.api.business_request_intake import get_token_verifier
from app.core.authentication import TokenVerifier, authenticate
from app.core.errors import AccessDeniedError, AppError
from app.core.preproduction_guard import ExecutionPolicy
from app.core.request_context import get_request_id
from app.db.session import get_engine
from app.schemas.business_request_intake import MAX_BODY_BYTES
from app.schemas.task_journey import (
    DecisionInput,
    DecisionOutput,
    InvalidTaskPageToken,
    RunReply,
    TaskListPage,
    TaskView,
)
from app.services.decision_service import decide_for_token
from app.services.runtime_execution_service import start_and_execute
from app.services.task_view_service import TaskViewService

router = APIRouter()
EngineDependency = Annotated[tuple[Engine, ExecutionPolicy], Depends(get_engine)]
VerifierDependency = Annotated[TokenVerifier, Depends(get_token_verifier)]


class StartConflict(AppError):
    code = "start_conflict"
    http_status = 409


class StartPending(AppError):
    code = "start_pending"
    http_status = 409


class StartKeyExpired(AppError):
    code = "start_key_expired"
    http_status = 409


class StartNoDurableResult(AppError):
    code = "start_no_durable_result"
    http_status = 409


class DecisionAbsent(AppError):
    code = "decision_absent"
    http_status = 503


class DecisionUnknown(AppError):
    code = "decision_unknown"
    http_status = 503


_START_ERRORS = {
    "conflict": (StartConflict, "Start key conflicts with an existing request"),
    "pending": (StartPending, "Start outcome is pending"),
    "expired": (StartKeyExpired, "Start key expired"),
    "no_durable_result": (StartNoDurableResult, "No durable start result"),
}


def _token(request: Request, verifier: TokenVerifier) -> str | None:
    scheme, separator, value = request.headers.get("authorization", "").partition(" ")
    token = value if separator and scheme.lower() == "bearer" else None
    authenticate(token, verifier)
    return token


def _invalid(location: str, field: str, message: str) -> RequestValidationError:
    return RequestValidationError(
        [{"loc": (location, field), "type": "value_error", "msg": message}]
    )


def _task_id(request: Request) -> UUID:
    try:
        return UUID(request.path_params["task_id"])
    except ValueError:
        raise _invalid("path", "task_id", "Invalid Task ID") from None


def _key(request: Request) -> str:
    keys = request.headers.getlist("idempotency-key")
    if (
        len(keys) != 1
        or not 1 <= len(keys[0]) <= 128
        or any(not "!" <= char <= "~" for char in keys[0])
    ):
        raise _invalid("header", "Idempotency-Key", "Invalid Idempotency-Key")
    return keys[0]


async def _decision_input(request: Request) -> DecisionInput:
    body = bytearray()
    try:
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                raise ValueError("Body limit exceeded")
            body.extend(chunk)
        return DecisionInput.from_body(body)
    except (ValueError, RecursionError):
        raise _invalid("body", "body", "Invalid Decision input") from None


@router.post("/tasks/{task_id}/runs", response_model=RunReply)
async def run_task(
    request: Request, db: EngineDependency, verifier: VerifierDependency
) -> RunReply:
    token = _token(request, verifier)
    task_id, key = _task_id(request), _key(request)
    async for chunk in request.stream():
        if chunk:
            raise _invalid("body", "body", "Start does not accept a request body")
    engine, policy = db
    reply = await run_in_threadpool(
        start_and_execute,
        engine,
        policy,
        verifier,
        token=token,
        request_id=get_request_id() or "",
        task_id=task_id,
        request_key=key,
    )
    if reply.status == "refused":
        raise AccessDeniedError()
    error = _START_ERRORS.get(reply.status)
    if error is not None:
        kind, message = error
        raise kind(message)
    return RunReply.model_validate(
        {
            "status": reply.status,
            "session_id": reply.session_id,
            "session_phase": reply.session_phase,
            "disposition": reply.disposition,
            "result_id": reply.result_id,
        }
    )


@router.post("/tasks/{task_id}/decisions", response_model=DecisionOutput)
async def decide_task(
    request: Request,
    db: EngineDependency,
    verifier: VerifierDependency,
) -> DecisionOutput:
    token = _token(request, verifier)
    task_id, key = _task_id(request), _key(request)
    content = await _decision_input(request)
    engine, policy = db
    reply = await run_in_threadpool(
        decide_for_token,
        engine,
        policy,
        verifier,
        token=token,
        request_id=get_request_id() or "",
        task_id=task_id,
        basis_result_id=content.basis_result_id,
        outcome=content.outcome,
        rationale=content.rationale,
        request_key=key,
    )
    if reply.decision_state == "refused":
        raise AccessDeniedError()
    if reply.decision_state == "absent":
        raise DecisionAbsent("Decision result absent")
    if reply.decision_state == "unknown":
        raise DecisionUnknown("Decision result unknown")
    return DecisionOutput.model_validate(
        {
            "decision_state": reply.decision_state,
            "decision_id": reply.decision_id,
            "recorded_phase": reply.recorded_phase,
        }
    )


@router.get("/tasks/{task_id}", response_model=TaskView)
def read_task(request: Request, db: EngineDependency, verifier: VerifierDependency) -> TaskView:
    token = _token(request, verifier)
    engine, policy = db
    return TaskViewService.read(
        engine,
        policy,
        verifier,
        token=token,
        request_id=get_request_id() or "",
        task_id=_task_id(request),
    )


@router.get("/tasks", response_model=TaskListPage)
def list_tasks(
    request: Request, db: EngineDependency, verifier: VerifierDependency,
) -> TaskListPage:
    bearer = _token(request, verifier)
    params: dict[str, str] = {}
    for key, value in request.query_params.multi_items():
        if key not in {"page_size", "page_token"} or key in params:
            raise _invalid("query", "parameters", "Invalid Task list parameters")
        params[key] = value
    size = params.get("page_size", "20")
    if re.fullmatch(r"[1-9][0-9]?", size) is None or int(size) > 50:
        raise _invalid("query", "page_size", "Invalid page size")
    page_token = params.get("page_token")
    if page_token is not None and not 1 <= len(page_token) <= 512:
        raise _invalid("query", "page_token", "Invalid page token")
    engine, policy = db
    try:
        return TaskViewService.list(
            engine, policy, verifier, token=bearer, request_id=get_request_id() or "",
            page_size=int(size), page_token=page_token,
        )
    except InvalidTaskPageToken:
        raise _invalid("query", "page_token", "Invalid page token") from None
