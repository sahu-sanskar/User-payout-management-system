from decimal import Decimal

from sqlalchemy.orm import Session

from ..enums import AdvancePayoutStatus, LedgerEntryType, SaleStatus
from ..errors import ConflictError, NotFoundError
from ..repositories import AdvancePayoutRepository, LedgerRepository, SaleRepository
from ..utils import money, utcnow


class ReconciliationService:
    """Admin transitions a pending sale to approved/rejected and posts the settlement."""

    def __init__(self, db: Session):
        self.db = db
        self.sales = SaleRepository(db)
        self.advances = AdvancePayoutRepository(db)
        self.ledger = LedgerRepository(db)

    def reconcile(self, sale_id: int, new_status: SaleStatus) -> dict:
        if new_status not in (SaleStatus.approved, SaleStatus.rejected):
            raise ConflictError("Reconciliation target must be approved or rejected.")

        sale = self.sales.get_for_update(sale_id)
        if sale is None:
            raise NotFoundError(f"Sale {sale_id} not found.")
        if sale.status != SaleStatus.pending:
            raise ConflictError(
                f"Sale {sale_id} already reconciled ({sale.status.value})."
            )

        advance = self.advances.get_for_sale(sale_id)
        advance_amount = (
            money(advance.amount)
            if advance and advance.status == AdvancePayoutStatus.transferred
            else Decimal("0.00")
        )

        earning = money(sale.earning)
        ledger_amount = Decimal("0.00")

        if new_status == SaleStatus.approved:
            # Pay the remaining earnings after netting the advance already sent.
            ledger_amount = money(earning - advance_amount)
            self.ledger.add(
                user_id=sale.user_id,
                sale_id=sale.id,
                type=LedgerEntryType.approval_settlement,
                amount=ledger_amount,
                description=f"Approved sale {sale.id}: earning {earning} - advance {advance_amount}",
            )
        else:  # rejected
            # Claw back the advance the user was not entitled to (skip if none paid).
            if advance_amount > 0:
                ledger_amount = money(-advance_amount)
                self.ledger.add(
                    user_id=sale.user_id,
                    sale_id=sale.id,
                    type=LedgerEntryType.rejection_clawback,
                    amount=ledger_amount,
                    description=f"Rejected sale {sale.id}: clawback advance {advance_amount}",
                )

        sale.status = new_status
        sale.reconciled_at = utcnow()
        self.db.commit()

        return {
            "sale_id": sale.id,
            "status": new_status.value,
            "advance_paid": advance_amount,
            "ledger_amount": ledger_amount,
        }
