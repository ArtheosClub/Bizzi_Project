"""Unserved V1 composition for synthetic fixture tests."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError

from app.api.health import router as health_router
from app.core.authentication import TokenVerifier, authenticate
from app.core.config import Settings
from app.core.errors import AppError, register_error_handlers
from app.core.request_context import RequestIDMiddleware, get_request_id
from app.core.supabase_verifier import SupabaseTokenVerifier
from app.schemas.task_journey import InvalidTaskPageToken, TaskListPage
from app.v1_product_connection import create_task_list_engine
from app.v1_product_custody import read_credential
from app.v1_product_policy import DatabaseDestination, V1ProductManifest, parse_manifest
from app.v1_task_list_adapter import list_tasks

if TYPE_CHECKING:
    from sqlalchemy import Engine

EXPECTED_MANIFEST_SHA256: str | None = None
EXPECTED_DESTINATION: DatabaseDestination | None = None
MANIFEST_PATH: str | None = None
TASK_LIST_CREDENTIAL_PATH: str | None = None
EXPECTED_UID: int | None = None

_ADMISSION_SENTINEL = object()


class LaunchRefused(ValueError):
    def __init__(self) -> None:
        super().__init__("V1 launch refused")


@dataclass(frozen=True, slots=True, init=False, repr=False)
class _Admission:
    manifest: V1ProductManifest
    engine: "Engine"
    verifier: TokenVerifier

    def __init__(
        self, manifest: V1ProductManifest, engine: "Engine", verifier: TokenVerifier,
        *, sentinel: object = None,
    ) -> None:
        if sentinel is not _ADMISSION_SENTINEL:
            raise LaunchRefused()
        object.__setattr__(self, "manifest", manifest)
        object.__setattr__(self, "engine", engine)
        object.__setattr__(self, "verifier", verifier)


def admit() -> _Admission:
    raise LaunchRefused()


def _assemble_fixture(
    raw: bytes,
    *,
    expected_sha256: str,
    expected_destination: DatabaseDestination,
    credential_path: str,
    expected_uid: int,
) -> _Admission:
    engine = None
    try:
        manifest = parse_manifest(
            raw, expected_sha256=expected_sha256, expected_destination=expected_destination,
        )
        engine = create_task_list_engine(
            manifest, read_credential(credential_path, expected_uid=expected_uid),
        )
        pins = manifest.identity
        settings = Settings.model_construct(
            identity_issuer=pins.issuer,
            identity_audience=pins.audience,
            identity_trust_bundle_path=Path(pins.verifier_bundle_path),
            identity_trust_bundle_sha256=pins.verifier_bundle_sha256,
            database_url="",
        )
        verifier = SupabaseTokenVerifier(settings)
        return _Admission(manifest, engine, verifier, sentinel=_ADMISSION_SENTINEL)
    except (ValueError, AppError):
        if engine is not None:
            engine.dispose()
    try:
        raise LaunchRefused() from None
    except LaunchRefused as refusal:
        refusal.__context__ = None
        raise


def _invalid(field: str, message: str) -> RequestValidationError:
    return RequestValidationError(
        [{"loc": ("query", field), "type": "value_error", "msg": message}]
    )


def _create_fixture_application(admission: _Admission) -> RequestIDMiddleware:
    if type(admission) is not _Admission:
        raise LaunchRefused()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    register_error_handlers(app)
    app.include_router(health_router)

    @app.get("/tasks", response_model=TaskListPage)
    def task_list(request: Request) -> TaskListPage:
        scheme, separator, value = request.headers.get("authorization", "").partition(" ")
        token = value if separator and scheme.lower() == "bearer" else None
        authenticate(token, admission.verifier)
        params: dict[str, str] = {}
        for key, value in request.query_params.multi_items():
            if key not in {"page_size", "page_token"} or key in params:
                raise _invalid("parameters", "Invalid Task list parameters")
            params[key] = value
        size = params.get("page_size", "20")
        if re.fullmatch(r"[1-9][0-9]?", size) is None or int(size) > 50:
            raise _invalid("page_size", "Invalid page size")
        page_token = params.get("page_token")
        if page_token is not None and not 1 <= len(page_token) <= 512:
            raise _invalid("page_token", "Invalid page token")
        try:
            return list_tasks(
                admission.engine, admission.manifest, admission.verifier,
                token=token, request_id=get_request_id() or "",
                page_size=int(size), page_token=page_token,
            )
        except InvalidTaskPageToken:
            raise _invalid("page_token", "Invalid page token") from None

    return RequestIDMiddleware(app)
