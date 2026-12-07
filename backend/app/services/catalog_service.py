"""Append-only Provider and Model creation for the persisted Owner."""

from uuid import UUID

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.core.authentication import TokenVerifier
from app.core.preproduction_guard import (
    POLICY_KEY,
    ExecutionPolicy,
    require_business_policy,
    require_engine,
    require_session,
)
from app.repositories import catalog_writer_repository as repository
from app.repositories.catalog_writer_repository import CatalogWriteResult
from app.services.audit_actions import MODEL_CREATED, PROVIDER_CREATED
from app.services.audit_service import AuditService, validate_actor
from app.services.identity_service import IdentityService


class CatalogService:
    @staticmethod
    def create_provider(
        engine: Engine,
        policy: ExecutionPolicy,
        verifier: TokenVerifier,
        *,
        token: str | None,
        request_id: str,
        key: str,
        kind: str,
    ) -> CatalogWriteResult:
        require_engine(engine, require_business_policy(policy))
        db = Session(
            engine.execution_options(isolation_level="READ COMMITTED"), info={POLICY_KEY: policy}
        )
        require_session(db)
        with db, db.begin():
            actor = IdentityService(db, verifier).resolve_actor_context(token, request_id)
            validate_actor(db, actor, actor.workspace_id, operation="provider.create")
            if not _label(key) or kind not in (
                "synthetic_no_call",
                "synthetic_deterministic",
                "openai_responses",
            ):
                return CatalogWriteResult("refused")
            created = repository.insert_provider(db, key, kind)
            if created is not None:
                AuditService.record_platform_catalog(
                    db, subject=created, action=PROVIDER_CREATED, actor_context=actor
                )
                return CatalogWriteResult("created", created.id)
            existing = repository.provider_by_key(db, key)
            if existing is not None and existing.kind == kind:
                return CatalogWriteResult("replayed", existing.id)
            return CatalogWriteResult("conflict")

    @staticmethod
    def create_model(
        engine: Engine,
        policy: ExecutionPolicy,
        verifier: TokenVerifier,
        *,
        token: str | None,
        request_id: str,
        provider_id: UUID,
        key: str,
        release: str,
    ) -> CatalogWriteResult:
        require_engine(engine, require_business_policy(policy))
        db = Session(
            engine.execution_options(isolation_level="READ COMMITTED"), info={POLICY_KEY: policy}
        )
        require_session(db)
        with db, db.begin():
            actor = IdentityService(db, verifier).resolve_actor_context(token, request_id)
            validate_actor(db, actor, actor.workspace_id, operation="model.create")
            if not _label(key) or not _label(release) or not isinstance(provider_id, UUID):
                return CatalogWriteResult("refused")
            if repository.provider(db, provider_id) is None:
                return CatalogWriteResult("refused")
            created = repository.insert_model(db, provider_id, key, release)
            if created is not None:
                AuditService.record_platform_catalog(
                    db, subject=created, action=MODEL_CREATED, actor_context=actor
                )
                return CatalogWriteResult("created", created.id)
            existing = repository.model_by_key(db, provider_id, key, release)
            if existing is not None:
                return CatalogWriteResult("replayed", existing.id)
            return CatalogWriteResult("conflict")


def _label(value: str) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 128
        and bool(value.strip())
        and "\0" not in value
    )
