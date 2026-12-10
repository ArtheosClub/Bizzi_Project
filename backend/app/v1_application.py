"""Unserved V1 application composition for the admitted synthetic venues."""

from collections.abc import Iterator

from fastapi import FastAPI
from sqlalchemy import Engine

from app.api.business_request_intake import get_token_verifier
from app.api.health import router as health_router
from app.api.task_journey import list_tasks
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.preproduction_guard import (
    ExecutionPolicy,
    require_business_policy,
    require_test_destination,
)
from app.core.request_context import RequestIDMiddleware
from app.core.supabase_verifier import SupabaseTokenVerifier
from app.db.session import get_engine, get_engine_for_policy
from app.schemas.task_journey import TaskListPage


def create_v1_application(*, policy: ExecutionPolicy) -> RequestIDMiddleware:
    selected = require_business_policy(policy)
    settings = get_settings()
    require_test_destination(settings.database_url, selected)

    def engine_dependency() -> Iterator[tuple[Engine, ExecutionPolicy]]:
        yield from get_engine_for_policy(selected)

    api = FastAPI(
        title="Bizzi V1 Synthetic Login",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
    )
    register_error_handlers(api)
    api.include_router(health_router)
    api.add_api_route(
        "/tasks", list_tasks, methods=["GET"], response_model=TaskListPage
    )
    api.dependency_overrides[get_token_verifier] = lambda: SupabaseTokenVerifier(
        settings
    )
    api.dependency_overrides[get_engine] = engine_dependency
    return RequestIDMiddleware(api)
