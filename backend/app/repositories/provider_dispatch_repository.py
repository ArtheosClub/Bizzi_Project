"""Workspace-bound persistence for the forward-only dispatch fence."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.provider_dispatch import ProviderDispatchFence


def insert_fence(session: Session, fence: ProviderDispatchFence) -> None:
    require_session(session)
    session.add(fence)
    session.flush()


def lock_fence(
    session: Session, workspace_id: UUID, session_id: UUID
) -> ProviderDispatchFence | None:
    require_session(session)
    return session.scalar(
        select(ProviderDispatchFence)
        .where(
            ProviderDispatchFence.workspace_id == workspace_id,
            ProviderDispatchFence.runtime_session_id == session_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def update_outcome(
    session: Session,
    workspace_id: UUID,
    session_id: UUID,
    expected_version: int,
    *,
    phase: str,
    outcome_at: datetime,
    response_id: str | None,
    observed_model: str | None,
    observed_tier: str | None,
    input_tokens: int | None,
    output_tokens: int | None,
    http_status: int | None,
) -> None:
    require_session(session)
    if phase not in {"replied", "failed_before_write", "uncertain"}:
        raise ValueError("Invalid fence transition")
    updated = session.scalar(
        update(ProviderDispatchFence)
        .where(
            ProviderDispatchFence.workspace_id == workspace_id,
            ProviderDispatchFence.runtime_session_id == session_id,
            ProviderDispatchFence.phase == "armed",
            ProviderDispatchFence.version == expected_version,
        )
        .values(
            phase=phase,
            version=ProviderDispatchFence.version + 1,
            outcome_at=outcome_at,
            response_id=response_id,
            observed_model=observed_model,
            observed_tier=observed_tier,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            http_status=http_status,
        )
        .returning(ProviderDispatchFence.version)
    )
    if updated != expected_version + 1:
        raise ValueError("Stale dispatch fence")
