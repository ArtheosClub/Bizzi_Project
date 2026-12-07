"""Owner-scoped binding under the Definition, binding and provider configuration locks."""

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
    AGENT_CONFIGURATION_BOUND,
    AGENT_CONFIGURATION_MODEL_REPLACED,
    CATALOG_ACTION_OPERATIONS,
)
from app.services.audit_service import AuditService, validate_actor
from app.services.identity_service import IdentityService


class AgentConfigurationService:
    @classmethod
    def bind(
        cls,
        engine: Engine,
        policy: ExecutionPolicy,
        verifier: TokenVerifier,
        *,
        token: str | None,
        request_id: str,
        workspace_id: UUID,
        agent_definition_id: UUID,
        model_id: UUID,
    ) -> CatalogWriteResult:
        return cls._change(
            engine,
            policy,
            verifier,
            token,
            request_id,
            workspace_id,
            agent_definition_id,
            model_id,
            None,
        )

    @classmethod
    def replace_model(
        cls,
        engine: Engine,
        policy: ExecutionPolicy,
        verifier: TokenVerifier,
        *,
        token: str | None,
        request_id: str,
        workspace_id: UUID,
        agent_definition_id: UUID,
        expected_model_id: UUID,
        model_id: UUID,
    ) -> CatalogWriteResult:
        if not isinstance(expected_model_id, UUID):
            return CatalogWriteResult("refused")
        return cls._change(
            engine,
            policy,
            verifier,
            token,
            request_id,
            workspace_id,
            agent_definition_id,
            model_id,
            expected_model_id,
        )

    @staticmethod
    def _change(
        engine: Engine,
        policy: ExecutionPolicy,
        verifier: TokenVerifier,
        token: str | None,
        request_id: str,
        workspace_id: UUID,
        agent_definition_id: UUID,
        model_id: UUID,
        expected_model_id: UUID | None,
    ) -> CatalogWriteResult:
        require_engine(engine, require_business_policy(policy))
        action = (
            AGENT_CONFIGURATION_BOUND
            if expected_model_id is None
            else AGENT_CONFIGURATION_MODEL_REPLACED
        )
        db = Session(
            engine.execution_options(isolation_level="READ COMMITTED"), info={POLICY_KEY: policy}
        )
        require_session(db)
        with db, db.begin():
            actor = IdentityService(db, verifier).resolve_actor_context(token, request_id)
            validate_actor(db, actor, workspace_id, operation=CATALOG_ACTION_OPERATIONS[action])
            if not isinstance(model_id, UUID) or not isinstance(agent_definition_id, UUID):
                return CatalogWriteResult("refused")
            if not repository.lock_definition(db, workspace_id, agent_definition_id):
                return CatalogWriteResult("refused")
            existing = repository.agent_configuration(db, workspace_id, agent_definition_id)
            model = repository.model(db, model_id)
            if model is None:
                return CatalogWriteResult("refused")
            config = repository.workspace_configuration(db, workspace_id, model.provider_id)
            if config is None or not config.enabled or config.credentials_reference is not None:
                return CatalogWriteResult("refused")
            if existing is not None:
                if existing.model_id == model_id:
                    return CatalogWriteResult("replayed", existing.id)
                if existing.model_id != expected_model_id:
                    return CatalogWriteResult("conflict")
                existing.model_id = model_id
                AuditService.record(
                    db,
                    subject=existing,
                    action=action,
                    content={"model_id": [str(expected_model_id), str(model_id)]},
                    expected_workspace_id=workspace_id,
                    actor_context=actor,
                )
                return CatalogWriteResult("updated", existing.id)
            if expected_model_id is not None:
                return CatalogWriteResult("conflict")
            created = repository.insert_agent_configuration(
                db, workspace_id, agent_definition_id, model_id
            )
            if created is None:
                concurrent = repository.agent_configuration(db, workspace_id, agent_definition_id)
                if concurrent is not None and concurrent.model_id == model_id:
                    return CatalogWriteResult("replayed", concurrent.id)
                return CatalogWriteResult("conflict")
            AuditService.record(
                db,
                subject=created,
                action=action,
                content={"id": [None, str(created.id)], "model_id": [None, str(model_id)]},
                expected_workspace_id=workspace_id,
                actor_context=actor,
            )
            return CatalogWriteResult("created", created.id)
