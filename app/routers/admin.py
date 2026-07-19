from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..schemas import AdvanceRunOut
from ..services import AdvancePayoutService

router = APIRouter(tags=["admin"])


@router.post("/admin/advance-payouts/run", response_model=AdvanceRunOut)
def run_advance_payouts(db: Session = Depends(get_db)):
    """Idempotent: already-advanced sales are skipped, safe to call repeatedly."""
    result = AdvancePayoutService(db).run_advance_job()
    return AdvanceRunOut(**result)
