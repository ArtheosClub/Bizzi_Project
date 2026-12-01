"""Synthetic in-process WP23; endpoint is the sole transaction boundary.

Authorization precedes body admission. The default verifier denies.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy.orm import Session

from app.core.authentication import RejectingTokenVerifier, TokenVerifier
from app.core.errors import AccessDeniedError, AppError, UnauthenticatedError
from app.core.preproduction_guard import require_session
from app.core.request_context import get_request_id
from app.db.session import get_db
from app.schemas.business_request_intake import (
    MAX_BODY_BYTES,
    BusinessRequestInput,
    BusinessRequestOutput,
)
from app.services.business_request_intake_service import BusinessRequestIntakeService
from app.services.identity_service import IdentityService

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


@router.post("/business-requests", status_code=201, response_model=BusinessRequestOutput)
async def create_business_request(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    verifier: Annotated[TokenVerifier, Depends(get_token_verifier)],
) -> BusinessRequestOutput:
    header = request.headers.get("authorization", "")
    scheme, separator, value = header.partition(" ")
    token = value if separator and scheme.lower() == "bearer" else None
    request_id = get_request_id() or ""
    require_session(db)
    try:
        with db.begin():
            context = IdentityService(db, verifier).resolve_actor_context(token, request_id)
            content = await _read_input(request)
            task_id = BusinessRequestIntakeService.create(
                db, actor_context=context, content=content
            )
            response = BusinessRequestOutput(task_id=task_id)
    except (UnauthenticatedError, AccessDeniedError, RequestValidationError):
        raise
    except Exception:
        # The transaction has exited, including rollback on a known failure.
        # Keep driver details and their traceback out of the shared handler.
        logger.error("Business request intake failed", extra={"request_id": request_id})
        raise AppError("Unexpected server error.") from None
    return response
