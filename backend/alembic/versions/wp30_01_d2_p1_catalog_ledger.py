"""Pin the D2-1 catalog extension and two-table ledger.

Revision ID: wp30_01
Revises: wp29_01
"""

import sqlalchemy as sa

from alembic import op

revision = "wp30_01"
down_revision = "wp29_01"
branch_labels = None
depends_on = None

_CONFIG = "workspace_provider_configurations"
_OLD_KINDS = "kind IN ('synthetic_no_call', 'synthetic_deterministic')"
_NEW_KINDS = "kind IN ('synthetic_no_call', 'synthetic_deterministic', 'openai_responses')"


def upgrade() -> None:
    op.execute(
        "LOCK TABLE providers, models, workspace_provider_configurations "
        "IN SHARE ROW EXCLUSIVE MODE"
    )
    op.execute(r"""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM workspace_provider_configurations AS c
                      LEFT JOIN providers AS p ON p.id = c.provider_id
                      WHERE p.id IS NULL OR c.credentials_reference IS NOT NULL)
             OR EXISTS (SELECT 1 FROM models AS m LEFT JOIN providers AS p ON p.id = m.provider_id
                        WHERE p.id IS NULL OR m.release !~ '\S')
             OR EXISTS (SELECT 1 FROM models GROUP BY provider_id, key, release HAVING count(*) > 1)
          THEN RAISE EXCEPTION 'D2-1 catalog upgrade preflight refused'; END IF;
        END $$;
    """)
    op.drop_constraint(op.f("ck_providers_synthetic_kind"), "providers", type_="check")
    op.create_check_constraint(op.f("ck_providers_catalog_kind"), "providers", _NEW_KINDS)
    op.create_unique_constraint("uq_providers_id_kind", "providers", ["id", "kind"])
    op.create_unique_constraint(
        "uq_models_provider_key_release", "models", ["provider_id", "key", "release"]
    )
    op.create_check_constraint(op.f("ck_models_release_nonblank"), "models", r"release ~ '\S'")
    op.add_column(_CONFIG, sa.Column("provider_kind", sa.String(32)))
    op.execute("""
        UPDATE workspace_provider_configurations AS c SET provider_kind = p.kind
          FROM providers AS p WHERE p.id = c.provider_id
    """)
    op.alter_column(_CONFIG, "provider_kind", nullable=False)
    op.create_foreign_key(
        "fk_workspace_provider_configurations_provider_kind",
        _CONFIG,
        "providers",
        ["provider_id", "provider_kind"],
        ["id", "kind"],
        ondelete="RESTRICT",
        onupdate="RESTRICT",
    )
    op.drop_constraint(
        op.f("ck_workspace_provider_configurations_no_credentials"), _CONFIG, type_="check"
    )
    op.create_check_constraint(
        op.f("ck_workspace_provider_configurations_credential_shape"),
        _CONFIG,
        "credentials_reference IS NULL OR (provider_kind = 'openai_responses' "
        "AND credentials_reference ~ '^secretref:[a-z0-9_]{1,64}$')",
    )
    op.execute("""
        CREATE TABLE spend_months (
          scope_key text NOT NULL CONSTRAINT ck_spend_months_scope CHECK (scope_key = 'mvp_p1'),
          month_utc date NOT NULL CONSTRAINT ck_spend_months_month
            CHECK ((isfinite(month_utc) AND extract(day from month_utc) = 1) IS TRUE),
          cap_micro_usd bigint NOT NULL CONSTRAINT ck_spend_months_cap
            CHECK (cap_micro_usd = 20000000),
          reserved_micro_usd bigint NOT NULL DEFAULT 0 CONSTRAINT ck_spend_months_reserved
            CHECK (reserved_micro_usd >= 0),
          settled_micro_usd bigint NOT NULL DEFAULT 0 CONSTRAINT ck_spend_months_settled
            CHECK (settled_micro_usd >= 0),
          overrun_micro_usd numeric(58,0) NOT NULL DEFAULT 0 CONSTRAINT ck_spend_months_overrun
            CHECK (overrun_micro_usd >= 0 AND overrun_micro_usd < 'Infinity'::numeric),
          frozen_at timestamptz,
          frozen_reason text CONSTRAINT ck_spend_months_frozen_reason
            CHECK (frozen_reason IN ('proven_overrun')),
          version bigint NOT NULL DEFAULT 1,
          CONSTRAINT pk_spend_months PRIMARY KEY (scope_key, month_utc),
          CONSTRAINT ck_spend_months_admission
            CHECK (CAST(reserved_micro_usd AS numeric) + settled_micro_usd <= cap_micro_usd),
          CONSTRAINT ck_spend_months_frozen_pair
            CHECK ((frozen_at IS NULL) = (frozen_reason IS NULL))
        )
    """)
    op.execute("""
        CREATE TABLE spend_reservations (
          runtime_session_id uuid CONSTRAINT pk_spend_reservations PRIMARY KEY,
          scope_key text NOT NULL,
          month_utc date NOT NULL,
          amount_micro_usd bigint NOT NULL CONSTRAINT ck_spend_reservations_amount
            CHECK (amount_micro_usd = 100000),
          admission_bound_micro_usd bigint NOT NULL CONSTRAINT ck_spend_reservations_bound
            CHECK (admission_bound_micro_usd BETWEEN 0 AND 100000),
          state text NOT NULL CONSTRAINT ck_spend_reservations_state
            CHECK (state IN ('reserved', 'settled', 'no_charge', 'held')),
          evidence_kind text CONSTRAINT ck_spend_reservations_evidence_kind
            CHECK (evidence_kind IN
                ('attributed_charge', 'verified_no_send_no_charge', 'uncertain')),
          evidence_ref text CONSTRAINT ck_spend_reservations_evidence_ref
            CHECK (evidence_ref IS NULL OR char_length(evidence_ref) BETWEEN 1 AND 256),
          charged_micro_usd bigint CONSTRAINT ck_spend_reservations_charged
            CHECK (charged_micro_usd >= 0),
          overrun_micro_usd bigint NOT NULL DEFAULT 0 CONSTRAINT ck_spend_reservations_overrun
            CHECK (overrun_micro_usd >= 0),
          created_at timestamptz NOT NULL,
          evidence_recorded_at timestamptz,
          version bigint NOT NULL DEFAULT 1,
          adverse_pending_at timestamptz,
          CONSTRAINT fk_spend_reservations_runtime_session_id_runtime_sessions
            FOREIGN KEY (runtime_session_id) REFERENCES runtime_sessions (id)
            ON DELETE RESTRICT ON UPDATE RESTRICT,
          CONSTRAINT fk_spend_reservations_scope_key_spend_months
            FOREIGN KEY (scope_key, month_utc) REFERENCES spend_months (scope_key, month_utc)
            ON DELETE RESTRICT ON UPDATE RESTRICT,
          CONSTRAINT ck_spend_reservations_pending
            CHECK (state = 'reserved' OR adverse_pending_at IS NULL),
          CONSTRAINT ck_spend_reservations_row_reserved CHECK (state <> 'reserved' OR (
            evidence_kind IS NULL AND evidence_ref IS NULL AND charged_micro_usd IS NULL
            AND evidence_recorded_at IS NULL AND overrun_micro_usd = 0) IS TRUE),
          CONSTRAINT ck_spend_reservations_row_settled CHECK (state <> 'settled' OR (
            evidence_kind = 'attributed_charge' AND evidence_ref IS NOT NULL
            AND charged_micro_usd IS NOT NULL AND evidence_recorded_at IS NOT NULL
            AND overrun_micro_usd = greatest(charged_micro_usd - amount_micro_usd, 0)) IS TRUE),
          CONSTRAINT ck_spend_reservations_row_no_charge CHECK (state <> 'no_charge' OR (
            evidence_kind = 'verified_no_send_no_charge' AND evidence_ref IS NOT NULL
            AND evidence_recorded_at IS NOT NULL AND charged_micro_usd = 0
            AND overrun_micro_usd = 0) IS TRUE),
          CONSTRAINT ck_spend_reservations_row_held CHECK (state <> 'held' OR (
            evidence_kind = 'uncertain' AND charged_micro_usd IS NULL
            AND evidence_recorded_at IS NOT NULL AND overrun_micro_usd = 0) IS TRUE)
        )
    """)


def downgrade() -> None:
    op.execute("""
        LOCK TABLE providers, models, workspace_provider_configurations, spend_months,
          spend_reservations IN SHARE ROW EXCLUSIVE MODE
    """)
    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM providers WHERE kind = 'openai_responses')
             OR EXISTS (SELECT 1 FROM workspace_provider_configurations
                        WHERE credentials_reference IS NOT NULL)
             OR EXISTS (SELECT 1 FROM spend_months)
             OR EXISTS (SELECT 1 FROM spend_reservations)
          THEN RAISE EXCEPTION 'D2-1 downgrade would discard catalog or ledger state'; END IF;
        END $$;
    """)
    op.drop_table("spend_reservations")
    op.drop_table("spend_months")
    op.drop_constraint(
        op.f("ck_workspace_provider_configurations_credential_shape"),
        _CONFIG,
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_workspace_provider_configurations_no_credentials"),
        _CONFIG,
        "credentials_reference IS NULL",
    )
    op.drop_constraint(
        "fk_workspace_provider_configurations_provider_kind", _CONFIG, type_="foreignkey"
    )
    op.drop_column(_CONFIG, "provider_kind")
    op.drop_constraint(op.f("ck_models_release_nonblank"), "models", type_="check")
    op.drop_constraint("uq_models_provider_key_release", "models", type_="unique")
    op.drop_constraint("uq_providers_id_kind", "providers", type_="unique")
    op.drop_constraint(op.f("ck_providers_catalog_kind"), "providers", type_="check")
    op.create_check_constraint(op.f("ck_providers_synthetic_kind"), "providers", _OLD_KINDS)
