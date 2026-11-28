"""WP18 A-15: append-only Event schema with the fixed Block 5 taxonomy."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "wp18_01"
down_revision: str | Sequence[str] | None = "adw02_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Keep the revision independent of future application model and catalog changes.
TYPES_BY_KIND = {
    "Task": ("task.created", "task.completed", "task.cancelled"),
    "RuntimeSession": (
        "runtime_session.started",
        "runtime_session.completed",
        "runtime_session.failed",
    ),
    "Result": ("result.produced", "result.review_passed", "result.review_failed"),
    "Decision": ("decision.approved", "decision.rejected", "decision.rework_requested"),
}


def upgrade() -> None:
    events = [
        (event_type, kind)
        for kind, event_types in TYPES_BY_KIND.items()
        for event_type in event_types
    ]
    event_types = ", ".join(repr(event_type) for event_type, _ in events)
    kinds = ", ".join(repr(kind) for kind in TYPES_BY_KIND)
    pairs = ", ".join(f"({event_type!r}, {kind!r})" for event_type, kind in events)
    op.create_table(
        "events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_kind", sa.String(), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_events")),
        sa.UniqueConstraint("sequence", name=op.f("uq_events_sequence")),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f("fk_events_workspace_id_workspaces")
        ),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], name=op.f("fk_events_task_id_tasks")),
        sa.CheckConstraint(
            f"event_type IN ({event_types})", name=op.f("ck_events_event_type_is_known")
        ),
        sa.CheckConstraint(
            f"subject_kind IN ({kinds})", name=op.f("ck_events_subject_kind_is_known")
        ),
        sa.CheckConstraint(
            f"(event_type, subject_kind) IN ({pairs})",
            name=op.f("ck_events_event_type_matches_subject_kind"),
        ),
    )
    op.create_index("ix_events_workspace_id", "events", ["workspace_id"])
    op.create_index(
        "ix_events_workspace_task_time_sequence",
        "events",
        ["workspace_id", "task_id", "recorded_at", "sequence"],
    )


def downgrade() -> None:
    # The project admits this only for clean, disposable test databases.
    # Hold the lock through the check and drop so committed history cannot race it.
    op.execute("LOCK TABLE events IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM events) THEN
                RAISE EXCEPTION 'WP18 downgrade requires an empty Event table';
            END IF;
        END
        $$
    """)
    op.drop_table("events")
