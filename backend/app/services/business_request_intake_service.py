"""Synthetic V2 intake and the retained pair-staging fixture seam."""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.actor_context import ActorContext
from app.core.authentication import TokenVerifier, authenticate
from app.core.errors import AccessDeniedError
from app.core.preproduction_guard import (
    POLICY_KEY,
    ExecutionPolicy,
    require_business_policy,
    require_engine,
    require_session,
)
from app.models.business_request_idempotency import INTAKE_KEY_UNIQUE
from app.models.task import Task
from app.repositories import business_request_idempotency_repository, runtime_start_repository
from app.repositories.workspace_repository import lock_for_runtime_configuration
from app.schemas.business_request_intake import BusinessRequestInput
from app.services.audit_service import validate_actor
from app.services.enterprise_object_service import EnterpriseObjectService
from app.services.identity_service import IdentityService
from app.services.runtime_contracts import digest
from app.services.task_service import TaskService


class IntakeState(StrEnum):
    CREATED = "created"
    REPLAY = "replay"
    CONFLICT = "conflict"
    ABSENT = "absent"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class IntakeReply:
    state: IntakeState
    task_id: UUID | None = None


class BusinessRequestIntakeService:
    @staticmethod
    def create(
        db: Session, *, actor_context: ActorContext, content: BusinessRequestInput
    ) -> UUID:
        """Stage a pair for the owning writer or existing synthetic fixtures."""
        require_session(db)
        source = EnterpriseObjectService.create_for_intake(
            db, actor_context=actor_context, content=content
        )
        return TaskService.create_for_intake(db, actor_context=actor_context, source=source)


def authorize_intake_for_token(
    engine: Engine, policy: ExecutionPolicy, verifier: TokenVerifier, *,
    token: str | None, request_id: str,
) -> ActorContext:
    policy = require_business_policy(policy)
    require_engine(engine, policy)
    authenticate(token, verifier)
    with Session(engine, info={POLICY_KEY: policy}) as db, db.begin():
        require_session(db)
        db.execute(text("SET TRANSACTION READ ONLY"))
        return IdentityService(db, verifier).resolve_actor_context(token, request_id)


def _authorize(db: Session, actor: ActorContext) -> None:
    try:
        validate_actor(db, actor, actor.workspace_id)
    except ValueError:
        raise AccessDeniedError() from None


def _lookup(
    session: Session, actor: ActorContext, request_key: str
) -> tuple[str, UUID, bool] | None:
    require_session(session)
    found = business_request_idempotency_repository.find(session, actor, request_key)
    if found is None:
        return None
    row, linked = found
    if row.membership_id != actor.membership_id:
        raise AccessDeniedError()
    return row.material_sha256, row.task_id, linked


def _match(fact: tuple[str, UUID, bool] | None, material: str) -> IntakeReply:
    if fact is None or not fact[2]:
        return IntakeReply(IntakeState.UNKNOWN)
    stored_material, task_id, _ = fact
    if stored_material != material:
        return IntakeReply(IntakeState.CONFLICT)
    return IntakeReply(IntakeState.REPLAY, task_id)


def _insert(
    session: Session, actor: ActorContext, *, request_key: str, material_sha256: str,
    task_id: UUID, enterprise_object_id: UUID,
) -> None:
    require_session(session)
    business_request_idempotency_repository.insert(
        session, actor, request_key=request_key, material_sha256=material_sha256,
        task_id=task_id, enterprise_object_id=enterprise_object_id,
    )


def _resolve(
    engine: Engine, policy: ExecutionPolicy, actor: ActorContext,
    request_key: str, material_sha256: str,
) -> IntakeReply:
    try:
        snapshot = engine.execution_options(isolation_level="REPEATABLE READ")
        with Session(snapshot, info={POLICY_KEY: policy}) as db, db.begin():
            require_session(db)
            db.execute(text("SET TRANSACTION READ ONLY"))
            _authorize(db, actor)
            return _match(_lookup(db, actor, request_key), material_sha256)
    except AccessDeniedError:
        raise
    except Exception:
        return IntakeReply(IntakeState.UNKNOWN)


def create_and_record(
    engine: Engine, policy: ExecutionPolicy, actor: ActorContext, *,
    content: BusinessRequestInput, request_key: str,
) -> IntakeReply:
    policy = require_business_policy(policy)
    require_engine(engine, policy)
    if (
        type(actor) is not ActorContext or not actor.request_id
        or type(content) is not BusinessRequestInput or type(request_key) is not str
        or not 1 <= len(request_key) <= 128
        or any(not "!" <= char <= "~" for char in request_key)
    ):
        raise AccessDeniedError()
    material = digest([
        "business-request-intake/body/v1", content.model_dump(mode="json", exclude_unset=True)
    ])
    lock_material = digest(
        ["business-request-intake/key/v1", str(actor.workspace_id),
         str(actor.actor_id), request_key]
    )
    lock_key = int.from_bytes(bytes.fromhex(lock_material)[:8], "big", signed=True)
    committing = False
    checked_absent = False
    rollback_confirmed = False
    writer = engine.execution_options(isolation_level="READ COMMITTED")
    try:
        with Session(writer, info={POLICY_KEY: policy}) as db:
            require_session(db)
            try:
                if not runtime_start_repository.try_key(db, lock_key):
                    runtime_start_repository.wait_key(db, lock_key)
                if not lock_for_runtime_configuration(
                    db, actor.workspace_id
                ) or not runtime_start_repository.lock_authority(db, actor):
                    raise AccessDeniedError()
                _authorize(db, actor)
                fact = _lookup(db, actor, request_key)
                if fact is not None:
                    return _match(fact, material)
                checked_absent = True
                task_id = BusinessRequestIntakeService.create(
                    db, actor_context=actor, content=content
                )
                object_id = db.scalar(
                    select(Task.source_object_id).where(
                        Task.workspace_id == actor.workspace_id, Task.id == task_id
                    )
                )
                if object_id is None:
                    raise ValueError("Invalid fresh intake linkage")
                _insert(
                    db, actor, request_key=request_key, material_sha256=material,
                    task_id=task_id, enterprise_object_id=object_id,
                )
                committing = True
                db.commit()
            except Exception:
                db.rollback()
                rollback_confirmed = True
                raise
    except Exception as exc:
        unique = (
            isinstance(exc, IntegrityError)
            and getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            == INTAKE_KEY_UNIQUE
        )
        if committing or unique:
            return _resolve(engine, policy, actor, request_key, material)
        if isinstance(exc, DBAPIError):
            if getattr(exc.orig, "sqlstate", None) == "55P03":
                return IntakeReply(IntakeState.UNKNOWN)
            if checked_absent and rollback_confirmed and not exc.connection_invalidated:
                return IntakeReply(IntakeState.ABSENT)
            return IntakeReply(IntakeState.UNKNOWN)
        if isinstance(exc, SQLAlchemyError) and (checked_absent and not rollback_confirmed):
            return IntakeReply(IntakeState.UNKNOWN)
        raise
    return IntakeReply(IntakeState.CREATED, task_id)
