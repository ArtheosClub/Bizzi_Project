"""Add the fixture-only durable dispatch fence and audit attribution."""

import sqlalchemy as sa

from alembic import op

revision = "wp31_01"
down_revision = "wp30_02"
branch_labels = None
depends_on = None

_ACTIONS = (
    "runtime_session.dispatch_armed",
    "runtime_session.dispatch_outcome_recorded",
    "runtime_session.dispatch_profile_breach",
)
_RUNTIME_UNIQUE = "uq_runtime_sessions_id_workspace_id"
_AUDIT_CHECK = "ck_audit_records_service_attribution"
_FREEZE_CHECK = "ck_spend_months_frozen_reason"

_OLD_AUDIT = (
    "(service_principal IS NULL AND service_origin IS NULL AND authority_basis IS NULL AND "
    "action IS NOT NULL AND subject_result_review_id IS NULL AND subject_decision_id IS NULL AND"
    " action NOT IN ('runtime_session.concluded', 'result.recorded', 'result_review.recorded', "
    "'decision.recorded', 'task.outcome_recorded')) OR (service_principal IS NOT NULL AND "
    "service_origin IS NOT NULL AND authority_basis IS NOT NULL AND action IS NOT NULL AND "
    "actor_id IS NULL AND membership_id IS NULL AND service_principal = 'platform_runtime_alpha'"
    " AND service_origin = 'trusted_runtime_runner' AND authority_basis = 'adw05_b3_7' AND "
    "((action = 'runtime_session.concluded' AND subject_runtime_session_id IS NOT NULL) OR "
    "(action = 'result.recorded' AND subject_result_id IS NOT NULL))) OR (service_principal IS "
    "NOT NULL AND service_origin IS NOT NULL AND authority_basis IS NOT NULL AND action IS NOT "
    "NULL AND actor_id IS NULL AND membership_id IS NULL AND service_principal = "
    "'platform_review_validator' AND service_origin = 'trusted_review_validator' AND "
    "authority_basis = 'adw05_b3_9' AND action = 'result_review.recorded' AND "
    "subject_result_review_id IS NOT NULL) OR (service_principal IS NULL AND service_origin IS "
    "NULL AND authority_basis IS NULL AND actor_id IS NOT NULL AND membership_id IS NOT NULL AND"
    " action IS NOT NULL AND action = 'decision.recorded' AND subject_decision_id IS NOT NULL) "
    "OR (service_principal IS NULL AND service_origin IS NULL AND authority_basis IS NULL AND "
    "actor_id IS NOT NULL AND membership_id IS NOT NULL AND action IS NOT NULL AND action = "
    "'task.outcome_recorded' AND subject_task_id IS NOT NULL)"
)
_NEW_AUDIT = (
    "(service_principal IS NULL AND service_origin IS NULL AND authority_basis IS NULL AND "
    "action IS NOT NULL AND subject_result_review_id IS NULL AND subject_decision_id IS NULL AND"
    " action NOT IN ('runtime_session.concluded', 'result.recorded', 'result_review.recorded', "
    "'decision.recorded', 'task.outcome_recorded', 'runtime_session.dispatch_armed', "
    "'runtime_session.dispatch_outcome_recorded', 'runtime_session.dispatch_profile_breach')) OR"
    " (service_principal IS NOT NULL AND service_origin IS NOT NULL AND authority_basis IS NOT "
    "NULL AND action IS NOT NULL AND actor_id IS NULL AND membership_id IS NULL AND "
    "service_principal = 'platform_runtime_alpha' AND service_origin = 'trusted_runtime_runner' "
    "AND authority_basis = 'adw05_b3_7' AND ((action = 'runtime_session.concluded' AND "
    "subject_runtime_session_id IS NOT NULL) OR (action = 'result.recorded' AND "
    "subject_result_id IS NOT NULL))) OR (service_principal IS NOT NULL AND service_origin IS "
    "NOT NULL AND authority_basis IS NOT NULL AND action IS NOT NULL AND actor_id IS NULL AND "
    "membership_id IS NULL AND service_principal = 'platform_review_validator' AND "
    "service_origin = 'trusted_review_validator' AND authority_basis = 'adw05_b3_9' AND action ="
    " 'result_review.recorded' AND subject_result_review_id IS NOT NULL) OR (service_principal "
    "IS NULL AND service_origin IS NULL AND authority_basis IS NULL AND actor_id IS NOT NULL AND"
    " membership_id IS NOT NULL AND action IS NOT NULL AND action = 'decision.recorded' AND "
    "subject_decision_id IS NOT NULL) OR (service_principal IS NULL AND service_origin IS NULL "
    "AND authority_basis IS NULL AND actor_id IS NOT NULL AND membership_id IS NOT NULL AND "
    "action IS NOT NULL AND action = 'task.outcome_recorded' AND subject_task_id IS NOT NULL) OR"
    " (service_principal IS NOT NULL AND service_origin IS NOT NULL AND authority_basis IS NOT "
    "NULL AND actor_id IS NULL AND membership_id IS NULL AND subject_runtime_session_id IS NOT "
    "NULL AND action IS NOT NULL AND service_principal = 'platform_dispatch_fixture' AND "
    "service_origin = 'trusted_dispatch_fixture' AND authority_basis = 'd2_4b_fixture' AND "
    "action IN ('runtime_session.dispatch_armed', 'runtime_session.dispatch_outcome_recorded', "
    "'runtime_session.dispatch_profile_breach'))"
)
_BOUND_REQUEST = (
    "state_version > 0 AND version > 0 AND request_bytes BETWEEN 1 AND 32256 AND pin_sha256 ~ "
    "'^[0-9a-f]{64}$' AND projection_sha256 ~ '^[0-9a-f]{64}$' AND request_sha256 ~ "
    "'^[0-9a-f]{64}$'"
)

_SELECTOR = (
    "provider_kind COLLATE \"C\" ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$' AND provider_key COLLATE "
    '"C" ~ \'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$\' AND model_key COLLATE "C" ~ '
    "'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$' AND model_release COLLATE \"C\" ~ "
    "'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$'"
)

_PHASE = "phase IN ('armed', 'replied', 'failed_before_write', 'uncertain')"

_OUTCOME = (
    "((phase = 'armed' AND outcome_at IS NULL AND response_id IS NULL AND observed_model IS NULL"
    " AND observed_tier IS NULL AND input_tokens IS NULL AND output_tokens IS NULL AND "
    "http_status IS NULL) OR (outcome_at IS NOT NULL AND outcome_at >= armed_at AND ((phase = "
    "'replied' AND response_id IS NOT NULL AND observed_model IS NOT NULL AND observed_tier IS "
    "NOT NULL AND input_tokens IS NOT NULL AND output_tokens IS NOT NULL AND http_status IS NOT "
    "NULL AND response_id COLLATE \"C\" ~ '^resp_[A-Za-z0-9_-]{1,123}$' AND observed_model COLLATE"
    ' "C" ~ \'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$\' AND observed_tier COLLATE "C" ~ '
    "'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$' AND input_tokens BETWEEN 0 AND 17000 AND output_tokens"
    " BETWEEN 0 AND 16000 AND http_status = 200) OR (phase = 'failed_before_write' AND "
    "response_id IS NULL AND observed_model IS NULL AND observed_tier IS NULL AND input_tokens "
    "IS NULL AND output_tokens IS NULL AND http_status IS NULL) OR (phase = 'uncertain' AND "
    "response_id IS NULL AND observed_model IS NULL AND observed_tier IS NULL AND input_tokens "
    "IS NULL AND output_tokens IS NULL AND (http_status IS NULL OR http_status BETWEEN 200 AND "
    "599))))) IS TRUE"
)


def _reserved_actions() -> bool:
    query = sa.text(
        "SELECT EXISTS (SELECT 1 FROM audit_records WHERE action IN :actions)"
    ).bindparams(sa.bindparam("actions", expanding=True))
    return bool(op.get_bind().scalar(query, {"actions": _ACTIONS}))


def _replace_check(table: str, name: str, predicate: str) -> None:
    op.drop_constraint(op.f(name), table, type_="check")
    op.create_check_constraint(op.f(name), table, predicate)


def upgrade() -> None:
    op.execute("LOCK TABLE spend_months, runtime_sessions, audit_records IN ACCESS EXCLUSIVE MODE")
    if _reserved_actions():
        raise RuntimeError("D2-4b upgrade refuses existing reserved audit actions")
    op.create_unique_constraint(_RUNTIME_UNIQUE, "runtime_sessions", ["id", "workspace_id"])
    op.create_table(
        "provider_dispatch_fences",
        sa.Column("runtime_session_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("invocation_id", sa.Uuid(), nullable=False),
        sa.Column("state_version", sa.Integer(), nullable=False),
        sa.Column("pin_sha256", sa.String(64), nullable=False),
        sa.Column("projection_sha256", sa.String(64), nullable=False),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("request_bytes", sa.Integer(), nullable=False),
        sa.Column("provider_kind", sa.String(32), nullable=False),
        sa.Column("provider_key", sa.String(128), nullable=False),
        sa.Column("model_key", sa.String(128), nullable=False),
        sa.Column("model_release", sa.String(128), nullable=False),
        sa.Column("phase", sa.String(32), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default=sa.text("1")),
        sa.Column("armed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("response_id", sa.String(128), nullable=True),
        sa.Column("observed_model", sa.String(128), nullable=True),
        sa.Column("observed_tier", sa.String(128), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("runtime_session_id", name="pk_provider_dispatch_fences"),
        sa.ForeignKeyConstraint(
            ("runtime_session_id", "workspace_id"),
            ("runtime_sessions.id", "runtime_sessions.workspace_id"),
            name="fk_provider_dispatch_fences_session_workspace",
            onupdate="RESTRICT",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(_BOUND_REQUEST, name=op.f("ck_provider_dispatch_fences_bound_request")),
        sa.CheckConstraint(_SELECTOR, name=op.f("ck_provider_dispatch_fences_selector")),
        sa.CheckConstraint(_PHASE, name=op.f("ck_provider_dispatch_fences_phase")),
        sa.CheckConstraint(_OUTCOME, name=op.f("ck_provider_dispatch_fences_outcome")),
    )
    _replace_check("audit_records", _AUDIT_CHECK, _NEW_AUDIT)
    _replace_check(
        "spend_months", _FREEZE_CHECK, "frozen_reason IN ('proven_overrun','profile_breach')"
    )


def downgrade() -> None:
    op.execute(
        "LOCK TABLE spend_months, runtime_sessions, provider_dispatch_fences, audit_records "
        "IN ACCESS EXCLUSIVE MODE"
    )
    if (
        op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM provider_dispatch_fences)"))
        or _reserved_actions()
        or op.get_bind().scalar(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM spend_months WHERE frozen_reason = 'profile_breach')"
            )
        )
    ):
        raise RuntimeError("D2-4b downgrade would discard dispatch evidence")
    op.drop_table("provider_dispatch_fences")
    op.drop_constraint(_RUNTIME_UNIQUE, "runtime_sessions", type_="unique")
    _replace_check("audit_records", _AUDIT_CHECK, _OLD_AUDIT)
    _replace_check("spend_months", _FREEZE_CHECK, "frozen_reason IN ('proven_overrun')")
