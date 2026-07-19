from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .enums import (
    AdvancePayoutStatus,
    LedgerEntryType,
    SaleStatus,
    WithdrawalStatus,
)
from .utils import utcnow

# BIGINT on Postgres, but INTEGER on SQLite so autoincrement works there.
PK = BigInteger().with_variant(Integer, "sqlite")
MONEY = Numeric(12, 2)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(PK, primary_key=True)
    handle: Mapped[str] = mapped_column(String(64), unique=True)   # e.g. "john_doe"
    name: Mapped[Optional[str]] = mapped_column(String(128))
    email: Mapped[Optional[str]] = mapped_column(String(255), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Brand(Base):
    __tablename__ = "brands"

    id: Mapped[int] = mapped_column(PK, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)     # e.g. "brand_1"


class Sale(Base):
    __tablename__ = "sales"

    id: Mapped[int] = mapped_column(PK, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    brand_id: Mapped[int] = mapped_column(ForeignKey("brands.id"))
    earning: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[SaleStatus] = mapped_column(
        Enum(SaleStatus, name="sale_status"), default=SaleStatus.pending
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    reconciled_at: Mapped[Optional[datetime]] = mapped_column(default=None)

    advance: Mapped[Optional["AdvancePayout"]] = relationship(back_populates="sale")

    __table_args__ = (
        Index("idx_sales_user_status", "user_id", "status"),
        Index("idx_sales_status", "status"),
    )


class AdvancePayout(Base):
    __tablename__ = "advance_payouts"

    id: Mapped[int] = mapped_column(PK, primary_key=True)
    # UNIQUE(sale_id) is the core idempotency guarantee: one advance per sale, ever.
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[AdvancePayoutStatus] = mapped_column(
        Enum(AdvancePayoutStatus, name="advance_payout_status"),
        default=AdvancePayoutStatus.pending,
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    transferred_at: Mapped[Optional[datetime]] = mapped_column(default=None)

    sale: Mapped["Sale"] = relationship(back_populates="advance")


class Withdrawal(Base):
    __tablename__ = "withdrawals"

    id: Mapped[int] = mapped_column(PK, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[WithdrawalStatus] = mapped_column(
        Enum(WithdrawalStatus, name="withdrawal_status"),
        default=WithdrawalStatus.requested,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    requested_at: Mapped[datetime] = mapped_column(default=utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(default=None)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text)

    __table_args__ = (Index("idx_withdrawals_user_time", "user_id", "requested_at"),)


class LedgerEntry(Base):
    """Source of truth for withdrawable balance. Immutable, append-only, signed amounts."""

    __tablename__ = "ledger_entries"

    id: Mapped[int] = mapped_column(PK, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    sale_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sales.id"))
    withdrawal_id: Mapped[Optional[int]] = mapped_column(ForeignKey("withdrawals.id"))
    type: Mapped[LedgerEntryType] = mapped_column(
        Enum(LedgerEntryType, name="ledger_entry_type")
    )
    amount: Mapped[Decimal] = mapped_column(MONEY)   # signed: + credit / - debit
    description: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (
        Index("idx_ledger_user", "user_id"),
        # A sale contributes at most ONE settlement/clawback entry (reconcile-once).
        Index(
            "uq_ledger_reconcile_per_sale",
            "sale_id",
            unique=True,
            sqlite_where=text(
                "type IN ('approval_settlement', 'rejection_clawback')"
            ),
            postgresql_where=text(
                "type IN ('approval_settlement', 'rejection_clawback')"
            ),
        ),
    )


class PayoutEvent(Base):
    """(Q2) Gateway webhook log. UNIQUE(withdrawal_id, external_event_id) makes
    failed-payout recovery idempotent — a retried webhook credits back at most once."""

    __tablename__ = "payout_events"

    id: Mapped[int] = mapped_column(PK, primary_key=True)
    withdrawal_id: Mapped[int] = mapped_column(ForeignKey("withdrawals.id"))
    external_event_id: Mapped[str] = mapped_column(String(128))
    result: Mapped[WithdrawalStatus] = mapped_column(
        Enum(WithdrawalStatus, name="payout_event_result")
    )
    payload: Mapped[Optional[dict]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (
        UniqueConstraint(
            "withdrawal_id", "external_event_id", name="uq_payout_event"
        ),
    )
