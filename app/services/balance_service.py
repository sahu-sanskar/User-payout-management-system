from decimal import Decimal

from sqlalchemy.orm import Session

from ..repositories import LedgerRepository


class BalanceService:
    """Withdrawable balance is *derived*: the signed sum of the user's ledger entries."""

    def __init__(self, db: Session):
        self.ledger = LedgerRepository(db)

    def get_withdrawable_balance(self, user_id: int) -> Decimal:
        return self.ledger.balance(user_id)
