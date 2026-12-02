"""Trusted request context, bounded ADW-02 records 4/5; not a runtime session."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ActorContext:
    actor_id: UUID
    workspace_id: UUID
    membership_id: UUID
    request_id: str


@dataclass(frozen=True, slots=True)
class ServiceActorContext:
    """Attribution built from the locked source session for WP21 conclusion."""

    principal: str
    origin: str
    authority_basis: str
    workspace_id: UUID
    invocation_id: UUID
