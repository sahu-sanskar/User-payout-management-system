"""Thin data-access layer. Each repository wraps queries for one aggregate so services
read as business logic, not SQL."""
from datetime import timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .enums import FAILED_WITHDRAWAL_STATES, LedgerEntryType
from .models import (
    AdvancePayout,
    Brand,
    LedgerEntry,
    PayoutEvent,
    Sale,
    User,
    Withdrawal,
)
from .utils import utcnow


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, user_id: int) -> Optional[User]:
        return self.db.get(User, user_id)

    def get_by_handle(self, handle: str) -> Optional[User]:
        return self.db.scalar(select(User).where(User.handle == handle))

    def get_for_update(self, user_id: int) -> Optional[User]:
        # Serializes concurrent withdrawals for a user (no-op on SQLite, real lock on PG).
        return self.db.scalar(
            select(User).where(User.id == user_id).with_for_update()
        )

    def create(self, handle: str, name: Optional[str], email: Optional[str]) -> User:
        user = User(handle=handle, name=name, email=email)
        self.db.add(user)
        self.db.flush()
        return user


class BrandRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_name(self, name: str) -> Optional[Brand]:
        return self.db.scalar(select(Brand).where(Brand.name == name))

    def create(self, name: str) -> Brand:
        brand = Brand(name=name)
        self.db.add(brand)
        self.db.flush()
        return brand


class SaleRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, sale_id: int) -> Optional[Sale]:
        return self.db.get(Sale, sale_id)

    def get_for_update(self, sale_id: int) -> Optional[Sale]:
        return self.db.scalar(
            select(Sale).where(Sale.id == sale_id).with_for_update()
        )

    def create(self, user_id: int, brand_id: int, earning: Decimal) -> Sale:
        sale = Sale(user_id=user_id, brand_id=brand_id, earning=earning)
        self.db.add(sale)
        self.db.flush()
        return sale

    def pending_without_advance(self):
        """Pending sales that have no advance_payout row yet (advance-job candidates)."""
        from .enums import SaleStatus

        return list(
            self.db.scalars(
                select(Sale)
                .outerjoin(AdvancePayout, AdvancePayout.sale_id == Sale.id)
                .where(Sale.status == SaleStatus.pending)
                .where(AdvancePayout.id.is_(None))
            )
        )


class AdvancePayoutRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_for_sale(self, sale_id: int) -> Optional[AdvancePayout]:
        return self.db.scalar(
            select(AdvancePayout).where(AdvancePayout.sale_id == sale_id)
        )

    def create(self, sale_id: int, user_id: int, amount: Decimal, **kw) -> AdvancePayout:
        adv = AdvancePayout(sale_id=sale_id, user_id=user_id, amount=amount, **kw)
        self.db.add(adv)
        self.db.flush()
        return adv


class LedgerRepository:
    def __init__(self, db: Session):
        self.db = db

    def balance(self, user_id: int) -> Decimal:
        total = self.db.scalar(
            select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
                LedgerEntry.user_id == user_id
            )
        )
        return Decimal(total)

    def add(self, **kw) -> LedgerEntry:
        entry = LedgerEntry(**kw)
        self.db.add(entry)
        self.db.flush()
        return entry

    def list_for_user(self, user_id: int):
        return list(
            self.db.scalars(
                select(LedgerEntry)
                .where(LedgerEntry.user_id == user_id)
                .order_by(LedgerEntry.id)
            )
        )


class WithdrawalRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, withdrawal_id: int) -> Optional[Withdrawal]:
        return self.db.get(Withdrawal, withdrawal_id)

    def get_for_update(self, withdrawal_id: int) -> Optional[Withdrawal]:
        return self.db.scalar(
            select(Withdrawal).where(Withdrawal.id == withdrawal_id).with_for_update()
        )

    def get_by_idempotency_key(self, key: str) -> Optional[Withdrawal]:
        return self.db.scalar(
            select(Withdrawal).where(Withdrawal.idempotency_key == key)
        )

    def active_within(self, user_id: int, hours: int) -> Optional[Withdrawal]:
        """Most recent non-failed withdrawal inside the cooldown window, if any."""
        cutoff = utcnow() - timedelta(hours=hours)
        return self.db.scalar(
            select(Withdrawal)
            .where(Withdrawal.user_id == user_id)
            .where(Withdrawal.requested_at >= cutoff)
            .where(Withdrawal.status.notin_(FAILED_WITHDRAWAL_STATES))
            .order_by(Withdrawal.requested_at.desc())
        )

    def create(self, user_id: int, amount: Decimal, idempotency_key: str) -> Withdrawal:
        w = Withdrawal(user_id=user_id, amount=amount, idempotency_key=idempotency_key)
        self.db.add(w)
        self.db.flush()
        return w


class PayoutEventRepository:
    def __init__(self, db: Session):
        self.db = db

    def record(self, withdrawal_id: int, external_event_id: str, result, payload=None):
        """Insert an event; returns None if it already exists (duplicate webhook)."""
        exists = self.db.scalar(
            select(PayoutEvent).where(
                PayoutEvent.withdrawal_id == withdrawal_id,
                PayoutEvent.external_event_id == external_event_id,
            )
        )
        if exists is not None:
            return None
        event = PayoutEvent(
            withdrawal_id=withdrawal_id,
            external_event_id=external_event_id,
            result=result,
            payload=payload,
        )
        self.db.add(event)
        self.db.flush()
        return event
