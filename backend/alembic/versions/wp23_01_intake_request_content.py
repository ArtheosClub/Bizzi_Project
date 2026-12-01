"""A-20: add bounded request content to the existing EnterpriseObject."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "wp23_01"
down_revision: str | Sequence[str] | None = "wp19_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "enterprise_objects"
_CHECK = "ck_enterprise_objects_request_content_shape"
_FIELDS = (
    ("request_problem_statement", sa.String(4096)),
    ("request_business_area", sa.String(120)),
    ("request_urgency", sa.String(32)),
    ("request_desired_outcome", sa.String(512)),
    ("request_known_constraints", sa.String(1024)),
    ("request_approval_required", sa.Boolean()),
)
_ALL_NULL = " AND ".join(f"{name} IS NULL" for name, _ in _FIELDS)


def upgrade() -> None:
    for name, field_type in _FIELDS:
        op.add_column(_TABLE, sa.Column(name, field_type, nullable=True))
    op.create_check_constraint(
        op.f(_CHECK),
        _TABLE,
        f"""({_ALL_NULL}) OR (
            type = 'business_request'
            AND request_problem_statement IS NOT NULL
            AND request_problem_statement ~ '[^[:space:]]'
        )""",
    )


def downgrade() -> None:
    # Serialize the emptiness check with the DDL in the migration transaction.
    op.execute("LOCK TABLE enterprise_objects IN ACCESS EXCLUSIVE MODE")
    op.execute(f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM enterprise_objects WHERE NOT ({_ALL_NULL})) THEN
                RAISE EXCEPTION 'WP23 downgrade would discard request content';
            END IF;
        END
        $$;
    """)
    op.drop_constraint(op.f(_CHECK), _TABLE, type_="check")
    for name, _ in reversed(_FIELDS):
        op.drop_column(_TABLE, name)
