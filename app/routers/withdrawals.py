from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import NotFoundError
from ..repositories import WithdrawalRepository
from ..schemas import CallbackIn, CallbackOut, WithdrawalOut, WithdrawIn
from ..services import WithdrawalService
from ..utils import money

router = APIRouter(tags=["withdrawals"])


@router.post(
    "/users/{user_id}/withdrawals", response_model=WithdrawalOut, status_code=201
)
def request_withdrawal(
    user_id: int, body: WithdrawIn, db: Session = Depends(get_db)
):
    result = WithdrawalService(db).request_withdrawal(
        user_id, body.amount, body.idempotency_key
    )
    return WithdrawalOut(id=result["id"], amount=result["amount"], status=result["status"])


@router.get("/withdrawals/{withdrawal_id}", response_model=WithdrawalOut)
def get_withdrawal(withdrawal_id: int, db: Session = Depends(get_db)):
    w = WithdrawalRepository(db).get(withdrawal_id)
    if w is None:
        raise NotFoundError(f"Withdrawal {withdrawal_id} not found.")
    return WithdrawalOut(id=w.id, amount=money(w.amount), status=w.status.value)


@router.post("/withdrawals/{withdrawal_id}/callback", response_model=CallbackOut)
def payout_callback(
    withdrawal_id: int, body: CallbackIn, db: Session = Depends(get_db)
):
    """(Q2) Payment-gateway webhook. Idempotent; failed outcomes credit the balance back."""
    result = WithdrawalService(db).handle_payout_callback(
        withdrawal_id, body.event_id, body.status, body.reason
    )
    return CallbackOut(**result)
