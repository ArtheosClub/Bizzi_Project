"""WP19 A-18: add schema-only AgentDefinition and RuntimeSession audit subjects."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "wp19_02"
down_revision: str | Sequence[str] | None = "wp21_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECK_NAME = "ck_audit_records_exactly_one_subject_reference"
_FIVE_PATHS = (
    "CAST(subject_workspace_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_enterprise_object_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_user_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_workspace_membership_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_task_id IS NOT NULL AS INTEGER)"
)
_SEVEN_PATHS = (
    f"{_FIVE_PATHS} + CAST(subject_agent_definition_id IS NOT NULL AS INTEGER) + "
    "CAST(subject_runtime_session_id IS NOT NULL AS INTEGER)"
)


def upgrade() -> None:
    op.add_column(
        "audit_records",
        sa.Column("subject_agent_definition_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "audit_records",
        sa.Column("subject_runtime_session_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.drop_constraint(op.f(_CHECK_NAME), "audit_records", type_="check")
    op.create_check_constraint(op.f(_CHECK_NAME), "audit_records", f"({_SEVEN_PATHS}) = 1")


def downgrade() -> None:
    # Serialize the refusal check with the DDL in Alembic's PostgreSQL transaction.
    op.execute("LOCK TABLE audit_records IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM audit_records
                WHERE subject_agent_definition_id IS NOT NULL
                   OR subject_runtime_session_id IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'WP19 downgrade would discard new-kind audit references';
            END IF;
        END
        $$;
    """)
    op.drop_constraint(op.f(_CHECK_NAME), "audit_records", type_="check")
    op.create_check_constraint(op.f(_CHECK_NAME), "audit_records", f"({_FIVE_PATHS}) = 1")
    op.drop_column("audit_records", "subject_runtime_session_id")
    op.drop_column("audit_records", "subject_agent_definition_id")
