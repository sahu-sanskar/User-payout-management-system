from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..enums import AdvancePayoutStatus
from ..repositories import AdvancePayoutRepository, SaleRepository
from ..utils import money, utcnow


class AdvancePayoutService:
    """Pays a 10% advance on every pending sale — exactly once per sale."""

    def __init__(self, db: Session):
        self.db = db
        self.sales = SaleRepository(db)
        self.advances = AdvancePayoutRepository(db)

    def run_advance_job(self) -> dict:
        candidates = self.sales.pending_without_advance()
        created = 0
        skipped = 0
        total = Decimal("0.00")

        for sale in candidates:
            amount = money(Decimal(sale.earning) * settings.advance_rate)
            try:
                # Nested savepoint so one duplicate doesn't abort the whole batch.
                with self.db.begin_nested():
                    self.advances.create(
                        sale_id=sale.id,
                        user_id=sale.user_id,
                        amount=amount,
                        status=AdvancePayoutStatus.transferred,  # simulate transfer OK
                        transferred_at=utcnow(),
                    )
                created += 1
                total += amount
            except IntegrityError:
                # UNIQUE(sale_id) tripped — advance already exists. Idempotent no-op.
                skipped += 1

        self.db.commit()
        return {
            "scanned": len(candidates),
            "advances_created": created,
            "skipped": skipped,
            "total_transferred": money(total),
        }
