"""Synthetic intake with persisted admission before bounded body receive."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from sqlalchemy import Engine
from starlette.concurrency import run_in_threadpool

from app.core.authentication import RejectingTokenVerifier, TokenVerifier
from app.core.errors import AppError
from app.core.preproduction_guard import ExecutionPolicy, ScopeViolationError
from app.core.request_context import get_request_id
from app.db.session import get_engine
from app.schemas.business_request_intake import (
    MAX_BODY_BYTES,
    BusinessRequestInput,
    BusinessRequestOutput,
)
from app.services.business_request_intake_service import (
    IntakeState,
    authorize_intake_for_token,
    create_and_record,
)

router = APIRouter()
logger = logging.getLogger(__name__)


def get_token_verifier() -> TokenVerifier:
    return RejectingTokenVerifier()


async def _read_input(request: Request) -> BusinessRequestInput:
    body = bytearray()
    try:
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                raise ValueError("Request body exceeds limit")
            body.extend(chunk)
        return BusinessRequestInput.from_body(body)
    except (ValueError, RecursionError):
        # The shared handler exposes these details to the client. Keep every
        # component static, including the location of unknown JSON keys.
        raise RequestValidationError(
            [{"loc": ("body",), "type": "value_error", "msg": "Invalid business request"}]
        ) from None


class IntakeConflictError(AppError):
    code = "intake_conflict"
    http_status = 409

    def __init__(self) -> None:
        super().__init__("The request key is already associated with different material")


class IntakeAbsentError(AppError):
    code = "intake_absent"
    http_status = 503

    def __init__(self) -> None:
        super().__init__("The intake did not commit")


class IntakeUnknownError(AppError):
    code = "intake_unknown"
    http_status = 503

    def __init__(self) -> None:
        super().__init__("The intake result could not be established")


def _read_key(request: Request) -> str:
    values = request.headers.getlist("idempotency-key")
    if len(values) != 1 or not 1 <= len(values[0]) <= 128 or any(
        not "!" <= char <= "~" for char in values[0]
    ):
        raise RequestValidationError(
            [{"loc": ("header", "Idempotency-Key"), "type": "value_error",
              "msg": "Invalid request key"}]
        )
    return values[0]


@router.post(
    "/business-requests", status_code=201, response_model=BusinessRequestOutput,
    responses={
        200: {"model": BusinessRequestOutput, "description": "Original intake result"},
        409: {"description": "Request material conflict"},
        503: {"description": "Intake absent or unknown"},
    },
)
async def create_business_request(
    request: Request,
    engine_policy: Annotated[tuple[Engine, ExecutionPolicy], Depends(get_engine)],
    verifier: Annotated[TokenVerifier, Depends(get_token_verifier)],
    response: Response,
) -> BusinessRequestOutput:
    header = request.headers.get("authorization", "")
    scheme, separator, value = header.partition(" ")
    token = value if separator and scheme.lower() == "bearer" else None
    request_id = get_request_id() or ""
    engine, policy = engine_policy
    try:
        actor = await run_in_threadpool(
            authorize_intake_for_token, engine, policy, verifier, token=token, request_id=request_id
        )
        request_key = _read_key(request)
        content = await _read_input(request)
        result = await run_in_threadpool(
            create_and_record, engine, policy, actor, content=content, request_key=request_key
        )
        if result.state == IntakeState.CONFLICT:
            raise IntakeConflictError()
        if result.state == IntakeState.ABSENT:
            raise IntakeAbsentError()
        if result.state == IntakeState.UNKNOWN:
            raise IntakeUnknownError()
        if result.task_id is None:
            raise RuntimeError("Successful intake without a task")
        if result.state == IntakeState.REPLAY:
            response.status_code = 200
        return BusinessRequestOutput(task_id=result.task_id)
    except (AppError, RequestValidationError, ScopeViolationError):
        raise
    except Exception:
        logger.error("Business request intake failed", extra={"request_id": request_id})
        raise AppError("Unexpected server error.") from None
