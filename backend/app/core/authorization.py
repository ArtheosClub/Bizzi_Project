"""Central owner-only policy, ADR-0006 and Owner record 4 Q07.

IdentityService obtains fresh persisted facts. The policy never trusts a
client-supplied Workspace or role; request context alone is insufficient.
"""

from dataclasses import dataclass
from uuid import UUID

from app.core.actor_context import ActorContext, ServiceActorContext
from app.core.errors import AccessDeniedError

ALPHA_PRINCIPAL = "platform_runtime_alpha"
RUNNER_ORIGIN = "trusted_runtime_runner"
CONCLUSION_BASIS = "adw05_b3_7"
REVIEW_PRINCIPAL = "platform_review_validator"
REVIEW_ORIGIN = "trusted_review_validator"
REVIEW_BASIS = "adw05_b3_9"
DISPATCH_FIXTURE = ("platform_dispatch_fixture", "trusted_dispatch_fixture", "d2_4b_fixture")


CATALOG_OWNER_OPERATIONS = frozenset({
    "provider.create", "model.create",
    "workspace_provider_configuration.configure", "workspace_provider_configuration.enable",
    "workspace_provider_configuration.disable", "agent_configuration.bind",
    "agent_configuration.replace_model",
})


@dataclass(frozen=True, slots=True)
class ReviewBinding:
    result_id: UUID
    workspace_id: UUID
    recording_invocation_id: UUID
    review_invocation_id: UUID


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

    def assert_dispatch_fixture(
        self,
        context: ServiceActorContext,
        *,
        workspace_id: UUID,
        invocation_id: UUID,
    ) -> None:
        if (
            type(context) is not ServiceActorContext
            or (context.principal, context.origin, context.authority_basis) != DISPATCH_FIXTURE
            or context.workspace_id != workspace_id
            or context.invocation_id != invocation_id
        ):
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

    def assert_result_review(
        self,
        context: ServiceActorContext,
        binding: ReviewBinding,
        *,
        result_id: UUID,
        workspace_id: UUID,
        recording_invocation_id: UUID,
        synthetic_target: bool,
    ) -> None:
        if (
            type(context) is not ServiceActorContext
            or context.principal != REVIEW_PRINCIPAL
            or context.origin != REVIEW_ORIGIN
            or context.authority_basis != REVIEW_BASIS
            or context.workspace_id != workspace_id
            or binding.workspace_id != workspace_id
            or binding.result_id != result_id
            or binding.recording_invocation_id != recording_invocation_id
            or context.invocation_id != binding.review_invocation_id
            or context.invocation_id == recording_invocation_id
            or not synthetic_target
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

    def assert_decision_record(
        self,
        context: ActorContext,
        *,
        member_id: UUID,
        membership_id: UUID,
        workspace_id: UUID,
        workspace_owner_id: UUID,
        role: str,
        resource_workspace_id: UUID,
    ) -> None:
        self.assert_owner(
            context,
            member_id=member_id,
            membership_id=membership_id,
            workspace_id=workspace_id,
            workspace_owner_id=workspace_owner_id,
            role=role,
            resource_workspace_id=resource_workspace_id,
        )

    def assert_task_record_outcome(
        self,
        context: ActorContext,
        *,
        member_id: UUID,
        membership_id: UUID,
        workspace_id: UUID,
        workspace_owner_id: UUID,
        role: str,
        resource_workspace_id: UUID,
    ) -> None:
        self.assert_owner(
            context,
            member_id=member_id,
            membership_id=membership_id,
            workspace_id=workspace_id,
            workspace_owner_id=workspace_owner_id,
            role=role,
            resource_workspace_id=resource_workspace_id,
        )

    def assert_task_read(
        self,
        context: ActorContext,
        *,
        member_id: UUID,
        membership_id: UUID,
        workspace_id: UUID,
        workspace_owner_id: UUID,
        role: str,
        resource_workspace_id: UUID,
    ) -> None:
        AuthorizationService.assert_owner(
            self,
            context,
            member_id=member_id,
            membership_id=membership_id,
            workspace_id=workspace_id,
            workspace_owner_id=workspace_owner_id,
            role=role,
            resource_workspace_id=resource_workspace_id,
        )

    def assert_task_list(
        self,
        context: ActorContext,
        *,
        member_id: UUID,
        membership_id: UUID,
        workspace_id: UUID,
        workspace_owner_id: UUID,
        role: str,
        resource_workspace_id: UUID,
    ) -> None:
        AuthorizationService.assert_owner(
            self,
            context,
            member_id=member_id,
            membership_id=membership_id,
            workspace_id=workspace_id,
            workspace_owner_id=workspace_owner_id,
            role=role,
            resource_workspace_id=resource_workspace_id,
        )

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
