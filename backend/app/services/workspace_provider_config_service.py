"""Owner-scoped enablement. D2-2 persists only NULL credential references."""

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
from app.services.audit_actions import (
    CATALOG_ACTION_OPERATIONS,
    WORKSPACE_PROVIDER_CONFIGURED,
    WORKSPACE_PROVIDER_DISABLED,
    WORKSPACE_PROVIDER_ENABLED,
)
from app.services.audit_service import AuditService, validate_actor
from app.services.identity_service import IdentityService


class WorkspaceProviderConfigService:
    @staticmethod
    def configure(
        engine: Engine,
        policy: ExecutionPolicy,
        verifier: TokenVerifier,
        *,
        token: str | None,
        request_id: str,
        workspace_id: UUID,
        provider_id: UUID,
        enabled: bool,
        credentials_reference: str | None,
    ) -> CatalogWriteResult:
        require_engine(engine, require_business_policy(policy))
        db = Session(
            engine.execution_options(isolation_level="READ COMMITTED"), info={POLICY_KEY: policy}
        )
        require_session(db)
        with db, db.begin():
            actor = IdentityService(db, verifier).resolve_actor_context(token, request_id)
            validate_actor(
                db,
                actor,
                workspace_id,
                operation=CATALOG_ACTION_OPERATIONS[WORKSPACE_PROVIDER_CONFIGURED],
            )
            if (
                not isinstance(provider_id, UUID)
                or type(enabled) is not bool
                or credentials_reference is not None
            ):
                return CatalogWriteResult("refused")
            stored_provider = repository.provider(db, provider_id)
            if stored_provider is None:
                return CatalogWriteResult("refused")
            created = repository.insert_workspace_configuration(
                db, workspace_id, provider_id, stored_provider.kind, enabled
            )
            if created is not None:
                AuditService.record(
                    db,
                    subject=created,
                    action=WORKSPACE_PROVIDER_CONFIGURED,
                    content={"id": [None, str(created.id)], "enabled": [None, enabled]},
                    expected_workspace_id=workspace_id,
                    actor_context=actor,
                )
                return CatalogWriteResult("created", created.id)
            existing = repository.workspace_configuration(db, workspace_id, provider_id)
            if (
                existing is not None
                and existing.enabled is enabled
                and existing.credentials_reference is None
                and existing.provider_kind == stored_provider.kind
            ):
                return CatalogWriteResult("replayed", existing.id)
            return CatalogWriteResult("conflict")

    @classmethod
    def enable(
        cls,
        engine: Engine,
        policy: ExecutionPolicy,
        verifier: TokenVerifier,
        *,
        token: str | None,
        request_id: str,
        workspace_id: UUID,
        provider_id: UUID,
        expected_enabled: bool,
    ) -> CatalogWriteResult:
        return cls._set_enabled(
            engine,
            policy,
            verifier,
            token,
            request_id,
            workspace_id,
            provider_id,
            expected_enabled,
            True,
        )

    @classmethod
    def disable(
        cls,
        engine: Engine,
        policy: ExecutionPolicy,
        verifier: TokenVerifier,
        *,
        token: str | None,
        request_id: str,
        workspace_id: UUID,
        provider_id: UUID,
        expected_enabled: bool,
    ) -> CatalogWriteResult:
        return cls._set_enabled(
            engine,
            policy,
            verifier,
            token,
            request_id,
            workspace_id,
            provider_id,
            expected_enabled,
            False,
        )

    @staticmethod
    def _set_enabled(
        engine: Engine,
        policy: ExecutionPolicy,
        verifier: TokenVerifier,
        token: str | None,
        request_id: str,
        workspace_id: UUID,
        provider_id: UUID,
        expected_enabled: bool,
        enabled: bool,
    ) -> CatalogWriteResult:
        require_engine(engine, require_business_policy(policy))
        action = WORKSPACE_PROVIDER_ENABLED if enabled else WORKSPACE_PROVIDER_DISABLED
        db = Session(
            engine.execution_options(isolation_level="READ COMMITTED"), info={POLICY_KEY: policy}
        )
        require_session(db)
        with db, db.begin():
            actor = IdentityService(db, verifier).resolve_actor_context(token, request_id)
            validate_actor(db, actor, workspace_id, operation=CATALOG_ACTION_OPERATIONS[action])
            if not isinstance(provider_id, UUID) or type(expected_enabled) is not bool:
                return CatalogWriteResult("refused")
            configuration = repository.workspace_configuration(db, workspace_id, provider_id)
            if configuration is None or configuration.credentials_reference is not None:
                return CatalogWriteResult("refused")
            if configuration.enabled is enabled:
                return CatalogWriteResult("replayed", configuration.id)
            if configuration.enabled is not expected_enabled:
                return CatalogWriteResult("conflict")
            configuration.enabled = enabled
            AuditService.record(
                db,
                subject=configuration,
                action=action,
                content={"enabled": [expected_enabled, enabled]},
                expected_workspace_id=workspace_id,
                actor_context=actor,
            )
            return CatalogWriteResult("updated", configuration.id)
