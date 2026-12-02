"""Central owner-only policy, ADR-0006 and Owner record 4 Q07.

IdentityService obtains fresh persisted facts. The policy never trusts a
client-supplied Workspace or role; request context alone is insufficient.
"""

from uuid import UUID

from app.core.actor_context import ActorContext, ServiceActorContext
from app.core.errors import AccessDeniedError

ALPHA_PRINCIPAL = "platform_runtime_alpha"
RUNNER_ORIGIN = "trusted_runtime_runner"
CONCLUSION_BASIS = "adw05_b3_7"


class AuthorizationService:
    def assert_runtime_execution(
        self,
        *,
        invocation_id: UUID,
        bound_invocation_id: UUID | None,
        workspace_id: UUID,
        resource_workspace_id: UUID,
    ) -> None:
        if bound_invocation_id != invocation_id or workspace_id != resource_workspace_id:
            raise AccessDeniedError()

    def assert_runtime_conclude(
        self,
        context: ServiceActorContext,
        *,
        workspace_id: UUID,
        invocation_id: UUID,
    ) -> None:
        if (
            type(context) is not ServiceActorContext
            or context.principal != ALPHA_PRINCIPAL
            or context.origin != RUNNER_ORIGIN
            or context.authority_basis != CONCLUSION_BASIS
            or context.workspace_id != workspace_id
            or context.invocation_id != invocation_id
        ):
            raise AccessDeniedError()

    def assert_result_record(
        self,
        context: ServiceActorContext,
        *,
        workspace_id: UUID,
        invocation_id: UUID,
        phase: str | None,
        disposition: str | None,
    ) -> None:
        if (
            type(context) is not ServiceActorContext
            or context.principal != ALPHA_PRINCIPAL
            or context.origin != RUNNER_ORIGIN
            or context.authority_basis != CONCLUSION_BASIS
            or context.workspace_id != workspace_id
            or context.invocation_id != invocation_id
            or phase != "concluded"
            or disposition != "completed"
        ):
            raise AccessDeniedError()

    def assert_runtime_start_replay(
        self, context: ActorContext, *, workspace_id: UUID, requester_id: UUID
    ) -> None:
        # The caller also runs the current persisted-owner verification.
        if type(context) is not ActorContext or (
            context.workspace_id != workspace_id or context.actor_id != requester_id
        ):
            raise AccessDeniedError()

    def assert_owner(
        self,
        context: ActorContext,
        *,
        membership_id: UUID,
        member_id: UUID,
        workspace_id: UUID,
        workspace_owner_id: UUID,
        role: str,
        resource_workspace_id: UUID,
    ) -> None:
        if (
            type(context) is not ActorContext
            or context.membership_id != membership_id
            or context.actor_id != member_id
            or context.actor_id != workspace_owner_id
            or context.workspace_id != workspace_id
            or resource_workspace_id != workspace_id
            or role != "owner"
        ):
            raise AccessDeniedError()
