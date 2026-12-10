"""Model aggregation — every ORM model must be imported here.

`Base.metadata` is populated as a side effect of a model class being
*defined*, which only happens when its module is imported. Alembic's
`env.py` imports this package precisely so that `target_metadata` reflects
every table before autogenerate runs.

**A model that is not imported here is invisible to autogenerate.** The
failure mode is not a missing migration — it is worse than that: once real
tables exist and metadata is empty (or partial), `alembic revision
--autogenerate` reads the difference as "these tables should not exist"
and emits `DROP TABLE` for them. That is data loss, not a style problem.

So: when you add a model, add it here in the same commit. The `__all__`
entry is what keeps the import from being removed as unused by a linter.
"""

from app.models.agent_definition import AgentDefinition
from app.models.audit_record import AuditRecord
from app.models.business_request_idempotency import BusinessRequestIdempotency
from app.models.context_package import ContextPackage
from app.models.decision import Decision
from app.models.enterprise_object import EnterpriseObject
from app.models.event import Event
from app.models.provider_dispatch import ProviderDispatchFence
from app.models.result import Result
from app.models.result_review import ResultReview
from app.models.runtime_conclusion import (
    RuntimeConclusionIdempotency,
    RuntimeConclusionTransition,
    RuntimeOutputHandoff,
)
from app.models.runtime_session import RuntimeSession
from app.models.runtime_start import RuntimeStartIdempotency, RuntimeStartTransition
from app.models.spend_ledger import SpendMonth, SpendReservation
from app.models.synthetic_catalog import (
    AgentConfiguration,
    Model,
    Provider,
    WorkspaceProviderConfiguration,
)
from app.models.task import Task
from app.models.task_outcome import TaskOutcomeRecord
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_membership import WorkspaceMembership

__all__ = [
    "WorkspaceProviderConfiguration",
    "Provider",
    "Model",
    "ContextPackage",
    "AgentConfiguration",
    "AgentDefinition",
    "AuditRecord",
    "BusinessRequestIdempotency",
    "EnterpriseObject",
    "Decision",
    "Event",
    "ProviderDispatchFence",
    "Result",
    "ResultReview",
    "RuntimeConclusionIdempotency",
    "RuntimeConclusionTransition",
    "RuntimeOutputHandoff",
    "RuntimeSession",
    "RuntimeStartIdempotency",
    "RuntimeStartTransition",
    "SpendMonth",
    "SpendReservation",
    "Task",
    "TaskOutcomeRecord",
    "User",
    "Workspace",
    "WorkspaceMembership",
]
