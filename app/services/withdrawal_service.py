from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from ..config import settings
from ..enums import (
    FAILED_WITHDRAWAL_STATES,
    LedgerEntryType,
    WithdrawalStatus,
)
from ..errors import (
    ConflictError,
    InsufficientBalanceError,
    NotFoundError,
    RateLimitedError,
)
from ..repositories import (
    LedgerRepository,
    PayoutEventRepository,
    UserRepository,
    WithdrawalRepository,
)
from ..utils import money, utcnow


class WithdrawalService:
    """User-initiated withdrawals (Q1) and failed-payout recovery (Q2)."""

    def __init__(self, db: Session):
        self.db = db
        self.users = UserRepository(db)
        self.withdrawals = WithdrawalRepository(db)
        self.ledger = LedgerRepository(db)
        self.events = PayoutEventRepository(db)

    # ---- Q1: request a withdrawal -----------------------------------------
    def request_withdrawal(
        self, user_id: int, amount: Decimal, idempotency_key: str
    ) -> dict:
        amount = money(amount)
        if amount <= 0:
            raise InsufficientBalanceError("Withdrawal amount must be positive.")

        # Idempotent replay: same key returns the original withdrawal, no double-debit.
        existing = self.withdrawals.get_by_idempotency_key(idempotency_key)
        if existing is not None:
            return self._as_dict(existing)

        user = self.users.get_for_update(user_id)   # serialize per-user
        if user is None:
            raise NotFoundError(f"User {user_id} not found.")

        if self.withdrawals.active_within(user_id, settings.withdrawal_cooldown_hours):
            raise RateLimitedError(
                f"Only one withdrawal allowed per {settings.withdrawal_cooldown_hours}h."
            )

        balance = self.ledger.balance(user_id)
        if amount > balance:
            raise InsufficientBalanceError(
                f"Amount {amount} exceeds withdrawable balance {balance}."
            )

        withdrawal = self.withdrawals.create(user_id, amount, idempotency_key)
        # Reserve the funds immediately so concurrent requests can't double-spend.
        self.ledger.add(
            user_id=user_id,
            withdrawal_id=withdrawal.id,
            type=LedgerEntryType.withdrawal,
            amount=money(-amount),
            description=f"Withdrawal {withdrawal.id} requested",
        )
        self.db.commit()
        return self._as_dict(withdrawal)

    # ---- Q2: payout callback / failed-payout recovery ---------------------
    def handle_payout_callback(
        self,
        withdrawal_id: int,
        external_event_id: str,
        result: WithdrawalStatus,
        reason: Optional[str] = None,
    ) -> dict:
        w = self.withdrawals.get_for_update(withdrawal_id)
        if w is None:
            raise NotFoundError(f"Withdrawal {withdrawal_id} not found.")

        # Guard invalid transitions before touching money.
        if result == WithdrawalStatus.success and w.status in FAILED_WITHDRAWAL_STATES:
            raise ConflictError("Cannot mark a reversed withdrawal as successful.")
        if result in FAILED_WITHDRAWAL_STATES and w.status == WithdrawalStatus.success:
            raise ConflictError("Cannot reverse an already-successful payout.")

        # Dedupe the webhook: a retry with the same event id is a no-op.
        event = self.events.record(withdrawal_id, external_event_id, result)
        if event is None:
            return {"id": w.id, "status": w.status.value, "processed": False}

        balance_restored = None
        if result == WithdrawalStatus.success:
            w.status = WithdrawalStatus.success
            w.completed_at = utcnow()
        else:  # failed / cancelled / rejected  → recover the funds
            already_reversed = w.status in FAILED_WITHDRAWAL_STATES
            w.status = result
            w.failure_reason = reason
            if not already_reversed:
                self.ledger.add(
                    user_id=w.user_id,
                    withdrawal_id=w.id,
                    type=LedgerEntryType.withdrawal_reversal,
                    amount=money(w.amount),   # + credit back
                    description=f"Reversal of failed withdrawal {w.id} ({result.value})",
                )
                balance_restored = money(w.amount)

        self.db.commit()
        return {
            "id": w.id,
            "status": w.status.value,
            "processed": True,
            "balance_restored": balance_restored,
        }

    @staticmethod
    def _as_dict(w) -> dict:
        return {
            "id": w.id,
            "user_id": w.user_id,
            "amount": money(w.amount),
            "status": w.status.value,
        }
