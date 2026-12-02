"""WP28 immutable Result, scoped audit subject and typed attribution.

Revision ID: wp28_01
Revises: wp27_01
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "wp28_01"
down_revision = "wp27_01"
branch_labels = None
depends_on = None

_NEW_EXACTLY_ONE_SUBJECT_REFERENCE = (
    "(CAST(subject_workspace_id IS NOT NULL AS INTEGER) + CAST(subject_enterprise_object_id "
    "IS NOT NULL AS INTEGER) + CAST(subject_user_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_workspace_membership_id IS NOT NULL AS INTEGER) + CAST(subject_task_id IS "
    "NOT NULL AS INTEGER) + CAST(subject_agent_definition_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_runtime_session_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_context_package_id IS NOT NULL AS INTEGER) + CAST(subject_result_id IS NOT "
    "NULL AS INTEGER)) = 1"
)

_NEW_SERVICE_ATTRIBUTION = (
    "(service_principal IS NULL AND service_origin IS NULL AND authority_basis IS NULL AND "
    "action IS NOT NULL AND action NOT IN ('runtime_session.concluded', 'result.recorded')) "
    "OR (service_principal IS NOT NULL AND service_origin IS NOT NULL AND authority_basis IS "
    "NOT NULL AND action IS NOT NULL AND actor_id IS NULL AND membership_id IS NULL AND "
    "service_principal = 'platform_runtime_alpha' AND service_origin = "
    "'trusted_runtime_runner' AND authority_basis = 'adw05_b3_7' AND ((action = "
    "'runtime_session.concluded' AND subject_runtime_session_id IS NOT NULL) OR (action = "
    "'result.recorded' AND subject_result_id IS NOT NULL)))"
)

_OLD_EXACTLY_ONE_SUBJECT_REFERENCE = (
    "(CAST(subject_workspace_id IS NOT NULL AS INTEGER) + CAST(subject_enterprise_object_id "
    "IS NOT NULL AS INTEGER) + CAST(subject_user_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_workspace_membership_id IS NOT NULL AS INTEGER) + CAST(subject_task_id IS "
    "NOT NULL AS INTEGER) + CAST(subject_agent_definition_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_runtime_session_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_context_package_id IS NOT NULL AS INTEGER)) = 1"
)

_OLD_SERVICE_ATTRIBUTION = (
    "(service_principal IS NULL AND service_origin IS NULL AND authority_basis IS NULL AND "
    "action IS NOT NULL AND action <> 'runtime_session.concluded') OR (service_principal IS "
    "NOT NULL AND service_origin IS NOT NULL AND authority_basis IS NOT NULL AND action IS "
    "NOT NULL AND subject_runtime_session_id IS NOT NULL AND actor_id IS NULL AND "
    "membership_id IS NULL AND service_principal = 'platform_runtime_alpha' AND "
    "service_origin = 'trusted_runtime_runner' AND authority_basis = 'adw05_b3_7' AND action "
    "= 'runtime_session.concluded')"
)


_EXCLUSIVE = "ck_audit_records_exactly_one_subject_reference"
_ATTRIBUTION = "ck_audit_records_service_attribution"


def _audit_constraints(exclusive: str, attribution: str) -> None:
    op.drop_constraint(op.f(_EXCLUSIVE), "audit_records", type_="check")
    op.drop_constraint(op.f(_ATTRIBUTION), "audit_records", type_="check")
    op.create_check_constraint(op.f(_EXCLUSIVE), "audit_records", exclusive)
    op.create_check_constraint(op.f(_ATTRIBUTION), "audit_records", attribution)


def upgrade() -> None:
    op.create_table(
        "results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("source_session_id", sa.Uuid(), nullable=False),
        sa.Column("agent_definition_id", sa.Uuid(), nullable=False),
        sa.Column("format_version", sa.String(32), nullable=False),
        sa.Column("content", JSONB(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("recording_invocation_id", sa.Uuid(), nullable=False),
        sa.Column("recorder_principal", sa.String(40), nullable=False),
        sa.Column("recorder_origin", sa.String(40), nullable=False),
        sa.Column("authority_basis", sa.String(40), nullable=False),
        sa.Column(
            "recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_results")),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f("fk_results_workspace_id_workspaces")
        ),
        sa.ForeignKeyConstraint(
            ["task_id"], ["tasks.id"], name=op.f("fk_results_task_id_tasks"), ondelete="NO ACTION"
        ),
        sa.UniqueConstraint("source_session_id", name=op.f("uq_results_source_session_id")),
        sa.CheckConstraint(
            "format_version = 'bizzi-result/1'", name=op.f("ck_results_format_version")
        ),
        sa.CheckConstraint(
            "recorder_principal = 'platform_runtime_alpha' "
            "AND recorder_origin = 'trusted_runtime_runner' AND authority_basis = 'adw05_b3_7'",
            name=op.f("ck_results_recorder_attribution"),
        ),
    )
    op.create_index(op.f("ix_results_workspace_id"), "results", ["workspace_id"])
    op.create_index(op.f("ix_results_task_id"), "results", ["task_id"])
    op.add_column("audit_records", sa.Column("subject_result_id", sa.Uuid(), nullable=True))
    _audit_constraints(_NEW_EXACTLY_ONE_SUBJECT_REFERENCE, _NEW_SERVICE_ATTRIBUTION)


def downgrade() -> None:
    op.execute("LOCK TABLE results, audit_records IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM results)
               OR EXISTS (SELECT 1 FROM audit_records
                          WHERE subject_result_id IS NOT NULL OR action = 'result.recorded')
            THEN RAISE EXCEPTION 'Downgrade would discard slice 2b evidence';
            END IF;
        END $$
    """)
    _audit_constraints(_OLD_EXACTLY_ONE_SUBJECT_REFERENCE, _OLD_SERVICE_ATTRIBUTION)
    op.drop_column("audit_records", "subject_result_id")
    op.drop_table("results")
