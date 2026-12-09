"""AuditActions — the ADR-0005 named-constant action vocabulary for WP19's
bounded AuditService scope.

ADR-0005 requires audit actions to be named constants, never ad-hoc
strings, precisely so a repository-wide search can find every place a
given business event is recorded.

The vocabulary covers A-11's callable slice and A-19's creation action, not every
mutation WP13/WP15 will eventually perform. A constant existing here
authorizes nothing by itself -- the create/update code paths on
EnterpriseObject and Task remain WP13/WP15 work; this module only names
what `AuditService.record(...)` accepts once those callers exist.

`TASK_COMPLETED` is deliberately absent. Completion is a phase
transition, and transition semantics belong to the ADR-0011 transition
service, which A-11 does not authorize as part of this bounded scope.
Adding it to the admissibility table would incorrectly allow
`AuditService.record(...)` to accept that action.

The compatibility mapping is immutable so ordinary runtime mutation cannot
widen the service-admissibility surface without review.
"""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from app.models.agent_definition import AgentDefinition
from app.models.context_package import ContextPackage
from app.models.decision import Decision
from app.models.enterprise_object import EnterpriseObject
from app.models.result import Result
from app.models.result_review import ResultReview
from app.models.runtime_session import RuntimeSession
from app.models.synthetic_catalog import AgentConfiguration, WorkspaceProviderConfiguration
from app.models.task import Task

ENTERPRISE_OBJECT_CREATED = "enterprise_object.created"
ENTERPRISE_OBJECT_UPDATED = "enterprise_object.updated"
TASK_CREATED = "task.created"
TASK_UPDATED = "task.updated"
AGENT_DEFINITION_CREATED = "agent_definition.created"
CONTEXT_PACKAGE_CREATED = "context_package.created"
RUNTIME_SESSION_STARTED = "runtime_session.started"
DISPATCH_ARMED = "runtime_session.dispatch_armed"
DISPATCH_OUTCOME_RECORDED = "runtime_session.dispatch_outcome_recorded"
DISPATCH_PROFILE_BREACH = "runtime_session.dispatch_profile_breach"
DISPATCH_ACTIONS = frozenset({DISPATCH_ARMED, DISPATCH_OUTCOME_RECORDED, DISPATCH_PROFILE_BREACH})
RUNTIME_SESSION_CONCLUDED = "runtime_session.concluded"
RESULT_RECORDED = "result.recorded"
RESULT_REVIEW_RECORDED = "result_review.recorded"
DECISION_RECORDED = "decision.recorded"
TASK_OUTCOME_RECORDED = "task.outcome_recorded"

PROVIDER_CREATED = "provider.created"
MODEL_CREATED = "model.created"
WORKSPACE_PROVIDER_CONFIGURED = "workspace_provider_configuration.configured"
WORKSPACE_PROVIDER_ENABLED = "workspace_provider_configuration.enabled"
WORKSPACE_PROVIDER_DISABLED = "workspace_provider_configuration.disabled"
AGENT_CONFIGURATION_BOUND = "agent_configuration.bound"
AGENT_CONFIGURATION_MODEL_REPLACED = "agent_configuration.model_replaced"

CATALOG_ACTION_OPERATIONS: Final[Mapping[str, str]] = MappingProxyType({
    PROVIDER_CREATED: "provider.create",
    MODEL_CREATED: "model.create",
    WORKSPACE_PROVIDER_CONFIGURED: "workspace_provider_configuration.configure",
    WORKSPACE_PROVIDER_ENABLED: "workspace_provider_configuration.enable",
    WORKSPACE_PROVIDER_DISABLED: "workspace_provider_configuration.disable",
    AGENT_CONFIGURATION_BOUND: "agent_configuration.bind",
    AGENT_CONFIGURATION_MODEL_REPLACED: "agent_configuration.replace_model",
})

#: The bounded service-admissibility surface: which actions may be recorded
#: against which subject type. A-11 grants the authorization; this table only
#: encodes the admissible pairs. `MappingProxyType` prevents accidental or
#: ordinary runtime widening by mutation -- it does not make the table
#: unreachable, since a module attribute can still be rebound, and `Final` is
#: enforced by static analysis only. `AuditService.record(...)` is what applies
#: the table.
ALLOWED_ACTIONS_BY_SUBJECT_TYPE: Final[Mapping[type, frozenset[str]]] = MappingProxyType(
    {
        EnterpriseObject: frozenset({ENTERPRISE_OBJECT_CREATED, ENTERPRISE_OBJECT_UPDATED}),
        Task: frozenset({TASK_CREATED, TASK_UPDATED, TASK_OUTCOME_RECORDED}),
        AgentDefinition: frozenset({AGENT_DEFINITION_CREATED}),
        ContextPackage: frozenset({CONTEXT_PACKAGE_CREATED}),
        RuntimeSession: frozenset({RUNTIME_SESSION_STARTED}),
        Result: frozenset({RESULT_RECORDED}),
        ResultReview: frozenset({RESULT_REVIEW_RECORDED}),
        Decision: frozenset({DECISION_RECORDED}),
        WorkspaceProviderConfiguration: frozenset({WORKSPACE_PROVIDER_CONFIGURED,
                                                   WORKSPACE_PROVIDER_ENABLED,
                                                   WORKSPACE_PROVIDER_DISABLED}),
        AgentConfiguration: frozenset({AGENT_CONFIGURATION_BOUND,
                                       AGENT_CONFIGURATION_MODEL_REPLACED}),
    }
)


# Record 4b: exclusive to AuditService.record_bootstrap, not ordinary record.
USER_BOOTSTRAP_CREATED = "user.bootstrap_created"
WORKSPACE_BOOTSTRAP_CREATED = "workspace.bootstrap_created"
MEMBERSHIP_BOOTSTRAP_CREATED = "workspace_membership.bootstrap_created"
BOOTSTRAP_ACTIONS = frozenset(
    {
        USER_BOOTSTRAP_CREATED,
        WORKSPACE_BOOTSTRAP_CREATED,
        MEMBERSHIP_BOOTSTRAP_CREATED,
    }
)
