"""Add the bounded immutable synthetic Result Review (AO).

Revision ID: wp28_02
Revises: wp28_01
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "wp28_02"
down_revision = "wp28_01"
branch_labels = None
depends_on = None

_OLD_EXACTLY_ONE_SUBJECT_REFERENCE = (
    "(CAST(subject_workspace_id IS NOT NULL AS INTEGER) + CAST(subject_enterprise_object_id IS "
    "NOT NULL AS INTEGER) + CAST(subject_user_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_workspace_membership_id IS NOT NULL AS INTEGER) + CAST(subject_task_id IS NOT "
    "NULL AS INTEGER) + CAST(subject_agent_definition_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_runtime_session_id IS NOT NULL AS INTEGER) + CAST(subject_context_package_id "
    "IS NOT NULL AS INTEGER) + CAST(subject_result_id IS NOT NULL AS INTEGER)) = 1"
)
_OLD_SERVICE_ATTRIBUTION = (
    "(service_principal IS NULL AND service_origin IS NULL AND authority_basis IS NULL AND "
    "action IS NOT NULL AND action NOT IN ('runtime_session.concluded', 'result.recorded')) OR "
    "(service_principal IS NOT NULL AND service_origin IS NOT NULL AND authority_basis IS NOT "
    "NULL AND action IS NOT NULL AND actor_id IS NULL AND membership_id IS NULL AND "
    "service_principal = 'platform_runtime_alpha' AND service_origin = 'trusted_runtime_runner' "
    "AND authority_basis = 'adw05_b3_7' AND ((action = 'runtime_session.concluded' AND "
    "subject_runtime_session_id IS NOT NULL) OR (action = 'result.recorded' AND "
    "subject_result_id IS NOT NULL)))"
)
_NEW_EXACTLY_ONE_SUBJECT_REFERENCE = (
    "(CAST(subject_workspace_id IS NOT NULL AS INTEGER) + CAST(subject_enterprise_object_id IS "
    "NOT NULL AS INTEGER) + CAST(subject_user_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_workspace_membership_id IS NOT NULL AS INTEGER) + CAST(subject_task_id IS NOT "
    "NULL AS INTEGER) + CAST(subject_agent_definition_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_runtime_session_id IS NOT NULL AS INTEGER) + CAST(subject_context_package_id "
    "IS NOT NULL AS INTEGER) + CAST(subject_result_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_result_review_id IS NOT NULL AS INTEGER)) = 1"
)
_NEW_SERVICE_ATTRIBUTION = (
    "(service_principal IS NULL AND service_origin IS NULL AND authority_basis IS NULL AND "
    "action IS NOT NULL AND subject_result_review_id IS NULL AND action NOT IN "
    "('runtime_session.concluded', 'result.recorded', 'result_review.recorded')) OR "
    "(service_principal IS NOT NULL AND service_origin IS NOT NULL AND authority_basis IS NOT "
    "NULL AND action IS NOT NULL AND actor_id IS NULL AND membership_id IS NULL AND "
    "service_principal = 'platform_runtime_alpha' AND service_origin = 'trusted_runtime_runner' "
    "AND authority_basis = 'adw05_b3_7' AND ((action = 'runtime_session.concluded' AND "
    "subject_runtime_session_id IS NOT NULL) OR (action = 'result.recorded' AND "
    "subject_result_id IS NOT NULL))) OR (service_principal IS NOT NULL AND service_origin IS "
    "NOT NULL AND authority_basis IS NOT NULL AND action IS NOT NULL AND actor_id IS NULL AND "
    "membership_id IS NULL AND service_principal = 'platform_review_validator' AND "
    "service_origin = 'trusted_review_validator' AND authority_basis = 'adw05_b3_9' AND action "
    "= 'result_review.recorded' AND subject_result_review_id IS NOT NULL)"
)
_REASONS = (
    "jsonb_typeof(reasons) = 'array' AND reasons <@ "
    """'["approval_flag_mismatch","assumptions_missing","risks_missing","symptoms_missing"]'"""
    "::jsonb AND ((outcome = 'passed') = (reasons = '[]'::jsonb))"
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
        "result_reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("result_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("rules_version", sa.String(32), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("reasons", JSONB(), nullable=False),
        sa.Column("result_content_sha256", sa.CHAR(64), nullable=False),
        sa.Column("review_invocation_id", sa.Uuid(), nullable=False),
        sa.Column("validator_principal", sa.String(40), nullable=False),
        sa.Column("validator_origin", sa.String(40), nullable=False),
        sa.Column("authority_basis", sa.String(40), nullable=False),
        sa.Column(
            "reviewed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_result_reviews")),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_result_reviews_workspace_id_workspaces"),
        ),
        sa.ForeignKeyConstraint(
            ["result_id"],
            ["results.id"],
            name=op.f("fk_result_reviews_result_id_results"),
            ondelete="NO ACTION",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            name=op.f("fk_result_reviews_task_id_tasks"),
            ondelete="NO ACTION",
        ),
        sa.UniqueConstraint("result_id", name=op.f("uq_result_reviews_result_id")),
        sa.CheckConstraint(
            "rules_version = 'bizzi-review/1'", name=op.f("ck_result_reviews_rules_version")
        ),
        sa.CheckConstraint(
            "outcome IN ('passed', 'failed')", name=op.f("ck_result_reviews_outcome")
        ),
        sa.CheckConstraint(_REASONS, name=op.f("ck_result_reviews_reasons")),
        sa.CheckConstraint(
            "validator_principal = 'platform_review_validator' "
            "AND validator_origin = 'trusted_review_validator' AND authority_basis = 'adw05_b3_9'",
            name=op.f("ck_result_reviews_validator_attribution"),
        ),
    )
    op.add_column("audit_records", sa.Column("subject_result_review_id", sa.Uuid(), nullable=True))
    _audit_constraints(_NEW_EXACTLY_ONE_SUBJECT_REFERENCE, _NEW_SERVICE_ATTRIBUTION)


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("LOCK TABLE result_reviews, audit_records IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM result_reviews)
               OR EXISTS (SELECT 1 FROM audit_records
                          WHERE subject_result_review_id IS NOT NULL
                             OR action = 'result_review.recorded')
            THEN RAISE EXCEPTION 'Downgrade would discard slice 3a evidence';
            END IF;
        END $$
    """)
    _audit_constraints(_OLD_EXACTLY_ONE_SUBJECT_REFERENCE, _OLD_SERVICE_ATTRIBUTION)
    op.drop_column("audit_records", "subject_result_review_id")
    op.drop_table("result_reviews")
