"""Bounded slice 2a start binding, service audit and conclusion facts.

Revision ID: wp27_01
Revises: wp25_01
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "wp27_01"
down_revision = "wp25_01"
branch_labels = None
depends_on = None

_SERVICE_CHECK = (
    "(service_principal IS NULL AND service_origin IS NULL AND authority_basis IS NULL "
    "AND action IS NOT NULL AND action <> 'runtime_session.concluded') OR "
    "(service_principal IS NOT NULL AND service_origin IS NOT NULL AND authority_basis IS NOT NULL "
    "AND action IS NOT NULL AND subject_runtime_session_id IS NOT NULL "
    "AND actor_id IS NULL AND membership_id IS NULL "
    "AND service_principal = 'platform_runtime_alpha' "
    "AND service_origin = 'trusted_runtime_runner' "
    "AND authority_basis = 'adw05_b3_7' AND action = 'runtime_session.concluded')"
)
_DISPOSITION_CHECK = (
    "(disposition IS NULL AND phase IS DISTINCT FROM 'concluded') OR "
    "(phase IS NOT NULL AND phase = 'concluded' AND disposition IS NOT NULL "
    "AND disposition IN ('completed', 'failed'))"
)
_TABLES = (
    "runtime_conclusion_transitions",
    "runtime_output_handoffs",
    "runtime_conclusion_idempotency",
)


def _create_session_fact(name: str, *columns: sa.Column) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        *columns,
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f(f"fk_{name}_workspace_id_workspaces")
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["runtime_sessions.id"],
            name=op.f(f"fk_{name}_session_id_runtime_sessions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{name}")),
        sa.UniqueConstraint("session_id", name=op.f(f"uq_{name}_session_id")),
    )
    op.create_index(op.f(f"ix_{name}_workspace_id"), name, ["workspace_id"])


def upgrade() -> None:
    for key in ("service_principal", "service_origin", "authority_basis"):
        op.add_column("audit_records", sa.Column(key, sa.String(40), nullable=True))
    op.create_check_constraint(
        op.f("ck_audit_records_service_attribution"), "audit_records", _SERVICE_CHECK
    )
    op.add_column("runtime_sessions", sa.Column("disposition", sa.String(16), nullable=True))
    op.create_check_constraint(
        op.f("ck_runtime_sessions_valid_disposition"), "runtime_sessions", _DISPOSITION_CHECK
    )
    for column in (
        sa.Column("projection_definition", JSONB(none_as_null=True), nullable=True),
        sa.Column("projection_sha256", sa.String(64), nullable=True),
        sa.Column("dispatch_invocation_id", sa.Uuid(), nullable=True),
    ):
        op.add_column("runtime_start_transitions", column)
    op.drop_constraint(op.f("ck_providers_no_call"), "providers", type_="check")
    op.create_check_constraint(
        op.f("ck_providers_synthetic_kind"),
        "providers",
        "kind IN ('synthetic_no_call', 'synthetic_deterministic')",
    )
    _create_session_fact(
        _TABLES[0],
        sa.Column("from_phase", sa.String(16), nullable=False),
        sa.Column("to_phase", sa.String(16), nullable=False),
        sa.Column("disposition", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(40), nullable=False),
        sa.Column("requester_invocation_id", sa.Uuid(), nullable=False),
        sa.Column("effective_principal", sa.String(40), nullable=False),
        sa.Column("authority_basis", sa.String(40), nullable=False),
        sa.Column("state_version", sa.Integer(), nullable=False),
        sa.Column("observations", JSONB(), nullable=False),
    )
    _create_session_fact(
        _TABLES[1],
        sa.Column("format_version", sa.String(32), nullable=False),
        sa.Column("content", JSONB(), nullable=False),
    )
    _create_session_fact(
        _TABLES[2],
        sa.Column("invocation_id", sa.Uuid(), nullable=False),
        sa.Column("principal", sa.String(40), nullable=False),
        sa.Column("origin", sa.String(40), nullable=False),
        sa.Column("authority_basis", sa.String(40), nullable=False),
        sa.Column("effect", sa.String(40), nullable=False),
        sa.Column("expected_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("material_evidence", JSONB(), nullable=False),
    )


def downgrade() -> None:
    op.execute("""
        LOCK TABLE audit_records, providers, runtime_sessions, runtime_start_transitions,
            runtime_conclusion_transitions, runtime_output_handoffs, runtime_conclusion_idempotency
        IN ACCESS EXCLUSIVE MODE
    """)
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM audit_records WHERE service_principal IS NOT NULL)
                OR EXISTS (SELECT 1 FROM providers WHERE kind = 'synthetic_deterministic')
                OR EXISTS (SELECT 1 FROM runtime_sessions WHERE disposition IS NOT NULL)
                OR EXISTS (SELECT 1 FROM runtime_start_transitions WHERE
                    dispatch_invocation_id IS NOT NULL OR projection_definition IS NOT NULL
                    OR projection_sha256 IS NOT NULL OR e1_pin ? 'provider_kind')
                OR EXISTS (SELECT 1 FROM runtime_conclusion_transitions)
                OR EXISTS (SELECT 1 FROM runtime_output_handoffs)
                OR EXISTS (SELECT 1 FROM runtime_conclusion_idempotency)
            THEN RAISE EXCEPTION 'Downgrade would discard slice 2a evidence';
            END IF;
        END $$
    """)
    for name in reversed(_TABLES):
        op.drop_table(name)
    op.drop_constraint(op.f("ck_providers_synthetic_kind"), "providers", type_="check")
    op.create_check_constraint(
        op.f("ck_providers_no_call"), "providers", "kind = 'synthetic_no_call'"
    )
    for key in ("dispatch_invocation_id", "projection_sha256", "projection_definition"):
        op.drop_column("runtime_start_transitions", key)
    op.drop_constraint(
        op.f("ck_runtime_sessions_valid_disposition"), "runtime_sessions", type_="check"
    )
    op.drop_column("runtime_sessions", "disposition")
    op.drop_constraint(op.f("ck_audit_records_service_attribution"), "audit_records", type_="check")
    for key in ("authority_basis", "service_origin", "service_principal"):
        op.drop_column("audit_records", key)
