"""Add bounded synthetic Decision and Task outcome (AQ).

Revision ID: wp29_01
Revises: wp28_02
"""

import sqlalchemy as sa

from alembic import op

revision = "wp29_01"
down_revision = "wp28_02"
branch_labels = None
depends_on = None

_OLD_EXACTLY_ONE_SUBJECT_REFERENCE = (
    "(CAST(subject_workspace_id IS NOT NULL AS INTEGER) + CAST(subject_enterprise_object_id "
    "IS NOT NULL AS INTEGER) + CAST(subject_user_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_workspace_membership_id IS NOT NULL AS INTEGER) + CAST(subject_task_id IS "
    "NOT NULL AS INTEGER) + CAST(subject_agent_definition_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_runtime_session_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_context_package_id IS NOT NULL AS INTEGER) + CAST(subject_result_id IS NOT "
    "NULL AS INTEGER) + CAST(subject_result_review_id IS NOT NULL AS INTEGER)) = 1"
)
_NEW_EXACTLY_ONE_SUBJECT_REFERENCE = (
    "(CAST(subject_workspace_id IS NOT NULL AS INTEGER) + CAST(subject_enterprise_object_id "
    "IS NOT NULL AS INTEGER) + CAST(subject_user_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_workspace_membership_id IS NOT NULL AS INTEGER) + CAST(subject_task_id IS "
    "NOT NULL AS INTEGER) + CAST(subject_agent_definition_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_runtime_session_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_context_package_id IS NOT NULL AS INTEGER) + CAST(subject_result_id IS NOT "
    "NULL AS INTEGER) + CAST(subject_result_review_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_decision_id IS NOT NULL AS INTEGER)) = 1"
)
_OLD_SERVICE_ATTRIBUTION = (
    "(service_principal IS NULL AND service_origin IS NULL AND authority_basis IS NULL AND "
    "action IS NOT NULL AND subject_result_review_id IS NULL AND action NOT IN "
    "('runtime_session.concluded', 'result.recorded', 'result_review.recorded')) OR "
    "(service_principal IS NOT NULL AND service_origin IS NOT NULL AND authority_basis IS NOT "
    "NULL AND action IS NOT NULL AND actor_id IS NULL AND membership_id IS NULL AND "
    "service_principal = 'platform_runtime_alpha' AND service_origin = "
    "'trusted_runtime_runner' AND authority_basis = 'adw05_b3_7' AND ((action = "
    "'runtime_session.concluded' AND subject_runtime_session_id IS NOT NULL) OR (action = "
    "'result.recorded' AND subject_result_id IS NOT NULL))) OR (service_principal IS NOT NULL "
    "AND service_origin IS NOT NULL AND authority_basis IS NOT NULL AND action IS NOT NULL "
    "AND actor_id IS NULL AND membership_id IS NULL AND service_principal = "
    "'platform_review_validator' AND service_origin = 'trusted_review_validator' AND "
    "authority_basis = 'adw05_b3_9' AND action = 'result_review.recorded' AND "
    "subject_result_review_id IS NOT NULL)"
)
_NEW_SERVICE_ATTRIBUTION = (
    "(service_principal IS NULL AND service_origin IS NULL AND authority_basis IS NULL AND "
    "action IS NOT NULL AND subject_result_review_id IS NULL AND subject_decision_id IS NULL "
    "AND action NOT IN ('runtime_session.concluded', 'result.recorded', "
    "'result_review.recorded', 'decision.recorded', 'task.outcome_recorded')) OR "
    "(service_principal IS NOT NULL AND service_origin IS NOT NULL AND authority_basis IS NOT "
    "NULL AND action IS NOT NULL AND actor_id IS NULL AND membership_id IS NULL AND "
    "service_principal = 'platform_runtime_alpha' AND service_origin = "
    "'trusted_runtime_runner' AND authority_basis = 'adw05_b3_7' AND ((action = "
    "'runtime_session.concluded' AND subject_runtime_session_id IS NOT NULL) OR (action = "
    "'result.recorded' AND subject_result_id IS NOT NULL))) OR (service_principal IS NOT NULL "
    "AND service_origin IS NOT NULL AND authority_basis IS NOT NULL AND action IS NOT NULL "
    "AND actor_id IS NULL AND membership_id IS NULL AND service_principal = "
    "'platform_review_validator' AND service_origin = 'trusted_review_validator' AND "
    "authority_basis = 'adw05_b3_9' AND action = 'result_review.recorded' AND "
    "subject_result_review_id IS NOT NULL) OR (service_principal IS NULL AND service_origin "
    "IS NULL AND authority_basis IS NULL AND actor_id IS NOT NULL AND membership_id IS NOT "
    "NULL AND action IS NOT NULL AND action = 'decision.recorded' AND subject_decision_id IS "
    "NOT NULL) OR (service_principal IS NULL AND service_origin IS NULL AND authority_basis "
    "IS NULL AND actor_id IS NOT NULL AND membership_id IS NOT NULL AND action IS NOT NULL "
    "AND action = 'task.outcome_recorded' AND subject_task_id IS NOT NULL)"
)
_DECISION_ROLE_CHECK = (
    "(outcome = 'approve' AND attribution_role = 'approved_by') OR (outcome IN ('reject', "
    "'rework') AND attribution_role = 'issued_by')"
)
_DECISION_RATIONALE_CHECK = (
    "(outcome = 'approve' OR rationale IS NOT NULL) AND (rationale IS NULL OR "
    "char_length(rationale) BETWEEN 1 AND 4000)"
)
_OUTCOME_PHASE_CHECK = (
    "phase_before = 'active' AND ((kind = 'completed' AND phase_after = 'completed') OR (kind "
    "= 'cancelled' AND phase_after = 'cancelled') OR (kind = 'rework_requested' AND "
    "phase_after = 'active'))"
)

_EXCLUSIVE = "ck_audit_records_exactly_one_subject_reference"
_ATTRIBUTION = "ck_audit_records_service_attribution"
_START = "runtime_start_transitions"
_START_PAIR = "ck_runtime_start_transitions_task_attempt_pair"
_START_POSITIVE = "ck_runtime_start_transitions_task_attempt_positive"
_START_UNIQUE = "uq_start_task_attempt_seq"


def _audit_constraints(exclusive: str, attribution: str) -> None:
    op.drop_constraint(op.f(_EXCLUSIVE), "audit_records", type_="check")
    op.drop_constraint(op.f(_ATTRIBUTION), "audit_records", type_="check")
    op.create_check_constraint(op.f(_EXCLUSIVE), "audit_records", exclusive)
    op.create_check_constraint(op.f(_ATTRIBUTION), "audit_records", attribution)


def upgrade() -> None:
    op.add_column(_START, sa.Column("task_id", sa.Uuid(), nullable=True))
    op.add_column(_START, sa.Column("task_attempt_seq", sa.BigInteger(), nullable=True))
    op.create_check_constraint(
        op.f(_START_PAIR), _START, "(task_id IS NULL) = (task_attempt_seq IS NULL)"
    )
    op.create_check_constraint(op.f(_START_POSITIVE), _START, "task_attempt_seq >= 1")
    op.create_unique_constraint(op.f(_START_UNIQUE), _START, ["task_id", "task_attempt_seq"])
    op.create_table(
        "decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("concerns_enterprise_object_id", sa.Uuid(), nullable=False),
        sa.Column("basis_result_id", sa.Uuid(), nullable=False),
        sa.Column("basis_review_id", sa.Uuid(), nullable=False),
        sa.Column("decided_by_actor_id", sa.Uuid(), nullable=False),
        sa.Column("decided_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column("attribution_role", sa.String(16), nullable=False),
        sa.Column("approver_is_run_requester", sa.Boolean(), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("request_digest", sa.CHAR(64), nullable=False),
        sa.Column(
            "decided_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decisions")),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f("fk_decisions_workspace_id_workspaces")
        ),
        sa.UniqueConstraint("basis_result_id", name=op.f("uq_decisions_basis_result_id")),
        sa.UniqueConstraint("basis_review_id", name=op.f("uq_decisions_basis_review_id")),
        sa.UniqueConstraint(
            "workspace_id",
            "decided_by_actor_id",
            "request_key",
            name=op.f("uq_decisions_workspace_actor_request_key"),
        ),
        sa.CheckConstraint(_DECISION_ROLE_CHECK, name=op.f("ck_decisions_outcome_role")),
        sa.CheckConstraint(_DECISION_RATIONALE_CHECK, name=op.f("ck_decisions_rationale")),
        sa.CheckConstraint(
            "char_length(request_key) BETWEEN 1 AND 128", name=op.f("ck_decisions_request_key")
        ),
    )
    op.create_table(
        "task_outcome_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("previous_record_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("phase_before", sa.String(32), nullable=False),
        sa.Column("phase_after", sa.String(32), nullable=False),
        sa.Column("basis_decision_id", sa.Uuid(), nullable=False),
        sa.Column("basis_attempt_seq", sa.BigInteger(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("membership_id", sa.Uuid(), nullable=False),
        sa.Column(
            "recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_task_outcome_records")),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_task_outcome_records_workspace_id_workspaces"),
        ),
        sa.ForeignKeyConstraint(
            ["task_id"], ["tasks.id"], name=op.f("fk_task_outcome_records_task_id_tasks")
        ),
        sa.UniqueConstraint(
            "task_id",
            "previous_record_id",
            name=op.f("uq_task_outcome_records_task_predecessor"),
            postgresql_nulls_not_distinct=True,
        ),
        sa.UniqueConstraint(
            "basis_decision_id",
            name=op.f("uq_task_outcome_records_basis_decision_id"),
        ),
        sa.CheckConstraint(_OUTCOME_PHASE_CHECK, name=op.f("ck_task_outcome_records_phase_kind")),
        sa.CheckConstraint(
            "basis_attempt_seq >= 1", name=op.f("ck_task_outcome_records_basis_attempt_seq")
        ),
    )
    op.add_column("audit_records", sa.Column("subject_decision_id", sa.Uuid(), nullable=True))
    _audit_constraints(_NEW_EXACTLY_ONE_SUBJECT_REFERENCE, _NEW_SERVICE_ATTRIBUTION)


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(
        "LOCK TABLE decisions, task_outcome_records, runtime_start_transitions, audit_records "
        "IN ACCESS EXCLUSIVE MODE"
    )
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM decisions)
               OR EXISTS (SELECT 1 FROM task_outcome_records)
               OR EXISTS (SELECT 1 FROM runtime_start_transitions
                          WHERE task_attempt_seq IS NOT NULL OR task_id IS NOT NULL)
               OR EXISTS (SELECT 1 FROM audit_records WHERE subject_decision_id IS NOT NULL
                          OR action IN ('decision.recorded', 'task.outcome_recorded'))
            THEN RAISE EXCEPTION 'Downgrade would discard slice 3b evidence';
            END IF;
        END $$
    """)
    _audit_constraints(_OLD_EXACTLY_ONE_SUBJECT_REFERENCE, _OLD_SERVICE_ATTRIBUTION)
    op.drop_column("audit_records", "subject_decision_id")
    op.drop_table("task_outcome_records")
    op.drop_table("decisions")
    op.drop_constraint(op.f(_START_UNIQUE), _START, type_="unique")
    op.drop_constraint(op.f(_START_POSITIVE), _START, type_="check")
    op.drop_constraint(op.f(_START_PAIR), _START, type_="check")
    op.drop_column(_START, "task_attempt_seq")
    op.drop_column(_START, "task_id")
