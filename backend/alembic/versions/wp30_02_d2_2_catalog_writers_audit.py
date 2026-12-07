"""D2-2 P-A catalog writer invariants and audit subjects."""

import sqlalchemy as sa

from alembic import op

revision = "wp30_02"
down_revision = "wp30_01"
branch_labels = None
depends_on = None

_COLUMNS = (
    "subject_provider_id",
    "subject_model_id",
    "subject_workspace_provider_configuration_id",
    "subject_agent_configuration_id",
)
_ACTIONS = (
    "provider.created",
    "model.created",
    "workspace_provider_configuration.configured",
    "workspace_provider_configuration.enabled",
    "workspace_provider_configuration.disabled",
    "agent_configuration.bound",
    "agent_configuration.model_replaced",
)
_KEYS = (
    (
        "workspace_provider_configurations",
        "provider_id",
        "uq_workspace_provider_configurations_workspace_provider",
    ),
    (
        "agent_configurations",
        "agent_definition_id",
        "uq_agent_configurations_workspace_agent_definition",
    ),
)
_OLD_EXACT = (
    "(CAST(subject_workspace_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_enterprise_object_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_user_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_workspace_membership_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_task_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_agent_definition_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_runtime_session_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_context_package_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_result_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_result_review_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_decision_id IS NOT NULL AS INTEGER)) = 1"
)
_NEW_EXACT = (
    "(CAST(subject_workspace_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_enterprise_object_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_user_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_workspace_membership_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_task_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_agent_definition_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_runtime_session_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_context_package_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_result_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_result_review_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_decision_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_provider_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_model_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_workspace_provider_configuration_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_agent_configuration_id IS NOT NULL AS INTEGER)) = 1"
)
_ACTION_SUBJECT = (
    "((action IN ('provider.created')) = (subject_provider_id IS NOT NULL))"
    " AND "
    "((action IN ('model.created')) = (subject_model_id IS NOT NULL))"
    " AND "
    "((action IN ('workspace_provider_configuration.configured', "
    "'workspace_provider_configuration.enabled', 'workspace_provider_configuration.disabled')) "
    "= (subject_workspace_provider_configuration_id IS NOT NULL))"
    " AND "
    "((action IN ('agent_configuration.bound', 'agent_configuration.model_replaced')) "
    "= (subject_agent_configuration_id IS NOT NULL))"
)


def _lock() -> None:
    op.execute(
        "LOCK TABLE audit_records, workspace_provider_configurations, agent_configurations "
        "IN ACCESS EXCLUSIVE MODE"
    )


def _has_reserved_action() -> bool:
    statement = sa.text("SELECT EXISTS (SELECT 1 FROM audit_records WHERE action IN :actions)")
    statement = statement.bindparams(sa.bindparam("actions", expanding=True))
    return bool(op.get_bind().scalar(statement, {"actions": _ACTIONS}))


def _replace_exact(predicate: str) -> None:
    name = op.f("ck_audit_records_exactly_one_subject_reference")
    op.drop_constraint(name, "audit_records", type_="check")
    op.create_check_constraint(name, "audit_records", predicate)


def upgrade() -> None:
    _lock()
    if _has_reserved_action():
        raise RuntimeError("D2-2 upgrade refuses existing reserved audit actions")
    for table, key, _ in _KEYS:
        duplicate = op.get_bind().scalar(
            sa.text(
                f"SELECT EXISTS (SELECT 1 FROM {table} "
                f"GROUP BY workspace_id, {key} HAVING count(*) > 1)"
            )
        )
        if duplicate:
            raise RuntimeError("D2-2 upgrade refuses duplicate configuration keys")
    for column in _COLUMNS:
        op.add_column("audit_records", sa.Column(column, sa.Uuid(), nullable=True))
    _replace_exact(_NEW_EXACT)
    op.create_check_constraint(
        op.f("ck_audit_records_catalog_action_subject"), "audit_records", _ACTION_SUBJECT
    )
    for table, key, name in _KEYS:
        op.create_unique_constraint(name, table, ["workspace_id", key])


def downgrade() -> None:
    _lock()
    conditions = " OR ".join(f"{column} IS NOT NULL" for column in _COLUMNS)
    has_subject = op.get_bind().scalar(
        sa.text(f"SELECT EXISTS (SELECT 1 FROM audit_records WHERE {conditions})")
    )
    if has_subject or _has_reserved_action():
        raise RuntimeError("D2-2 downgrade would discard catalog audit evidence")
    for table, _, name in reversed(_KEYS):
        op.drop_constraint(name, table, type_="unique")
    op.drop_constraint(
        op.f("ck_audit_records_catalog_action_subject"), "audit_records", type_="check"
    )
    _replace_exact(_OLD_EXACT)
    for column in reversed(_COLUMNS):
        op.drop_column("audit_records", column)
