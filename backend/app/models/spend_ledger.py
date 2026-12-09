"""Global P1 admission ledger, used by the synthetic persistence slice."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

SCOPE_KEY = "mvp_p1"
MONTHLY_CAP = 20_000_000
RESERVATION_AMOUNT = 100_000

_STATE_CHECKS = {
    "reserved": """evidence_kind IS NULL AND evidence_ref IS NULL
        AND charged_micro_usd IS NULL AND evidence_recorded_at IS NULL
        AND overrun_micro_usd = 0""",
    "settled": """evidence_kind = 'attributed_charge' AND evidence_ref IS NOT NULL
        AND charged_micro_usd IS NOT NULL AND evidence_recorded_at IS NOT NULL
        AND overrun_micro_usd = greatest(charged_micro_usd - amount_micro_usd, 0)""",
    "no_charge": """evidence_kind = 'verified_no_send_no_charge' AND evidence_ref IS NOT NULL
        AND evidence_recorded_at IS NOT NULL AND charged_micro_usd = 0 AND overrun_micro_usd = 0""",
    "held": """evidence_kind = 'uncertain' AND charged_micro_usd IS NULL
        AND evidence_recorded_at IS NOT NULL AND overrun_micro_usd = 0""",
}


class SpendMonth(Base):
    __tablename__ = "spend_months"
    __table_args__ = (
        CheckConstraint("scope_key = 'mvp_p1'", name="scope"),
        CheckConstraint(
            "(isfinite(month_utc) AND extract(day from month_utc) = 1) IS TRUE", name="month"
        ),
        CheckConstraint("cap_micro_usd = 20000000", name="cap"),
        CheckConstraint("reserved_micro_usd >= 0", name="reserved"),
        CheckConstraint("settled_micro_usd >= 0", name="settled"),
        CheckConstraint(
            "overrun_micro_usd >= 0 AND overrun_micro_usd < 'Infinity'::numeric", name="overrun"
        ),
        CheckConstraint(
            "CAST(reserved_micro_usd AS numeric) + settled_micro_usd <= cap_micro_usd",
            name="admission",
        ),
        CheckConstraint(
            "frozen_reason IN ('proven_overrun','profile_breach')", name="frozen_reason"
        ),
        CheckConstraint("(frozen_at IS NULL) = (frozen_reason IS NULL)", name="frozen_pair"),
    )

    scope_key: Mapped[str] = mapped_column(Text, primary_key=True)
    month_utc: Mapped[date] = mapped_column(Date, primary_key=True)
    cap_micro_usd: Mapped[int] = mapped_column(BigInteger)
    reserved_micro_usd: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    settled_micro_usd: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    overrun_micro_usd: Mapped[Decimal] = mapped_column(Numeric(58, 0), server_default=text("0"))
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    frozen_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))


class SpendReservation(Base):
    __tablename__ = "spend_reservations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["scope_key", "month_utc"],
            ["spend_months.scope_key", "spend_months.month_utc"],
            ondelete="RESTRICT",
            onupdate="RESTRICT",
        ),
        CheckConstraint("amount_micro_usd = 100000", name="amount"),
        CheckConstraint("admission_bound_micro_usd BETWEEN 0 AND 100000", name="bound"),
        CheckConstraint("state IN ('reserved', 'settled', 'no_charge', 'held')", name="state"),
        CheckConstraint(
            "evidence_kind IN ('attributed_charge', 'verified_no_send_no_charge', 'uncertain')",
            name="evidence_kind",
        ),
        CheckConstraint(
            "evidence_ref IS NULL OR char_length(evidence_ref) BETWEEN 1 AND 256",
            name="evidence_ref",
        ),
        CheckConstraint("charged_micro_usd >= 0", name="charged"),
        CheckConstraint("overrun_micro_usd >= 0", name="overrun"),
        CheckConstraint("state = 'reserved' OR adverse_pending_at IS NULL", name="pending"),
        *(
            CheckConstraint(f"state <> '{state}' OR ({condition}) IS TRUE", name=f"row_{state}")
            for state, condition in _STATE_CHECKS.items()
        ),
    )

    runtime_session_id: Mapped[UUID] = mapped_column(
        ForeignKey("runtime_sessions.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        primary_key=True,
    )
    scope_key: Mapped[str] = mapped_column(Text)
    month_utc: Mapped[date] = mapped_column(Date)
    amount_micro_usd: Mapped[int] = mapped_column(BigInteger)
    admission_bound_micro_usd: Mapped[int] = mapped_column(BigInteger)
    state: Mapped[str] = mapped_column(Text)
    evidence_kind: Mapped[str | None] = mapped_column(Text)
    evidence_ref: Mapped[str | None] = mapped_column(Text)
    charged_micro_usd: Mapped[int | None] = mapped_column(BigInteger)
    overrun_micro_usd: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    evidence_recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    adverse_pending_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
