from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ConflictError, NotFoundError
from ..repositories import LedgerRepository, UserRepository
from ..schemas import BalanceOut, CreateUserIn, LedgerEntryOut, UserOut
from ..services import BalanceService

router = APIRouter(tags=["users"])


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: CreateUserIn, db: Session = Depends(get_db)):
    repo = UserRepository(db)
    if repo.get_by_handle(body.handle):
        raise ConflictError(f"User '{body.handle}' already exists.")
    user = repo.create(body.handle, body.name, body.email)
    db.commit()
    return UserOut.model_validate(user)


@router.get("/users/{user_id}/balance", response_model=BalanceOut)
def get_balance(user_id: int, db: Session = Depends(get_db)):
    if UserRepository(db).get(user_id) is None:
        raise NotFoundError(f"User {user_id} not found.")
    balance = BalanceService(db).get_withdrawable_balance(user_id)
    return BalanceOut(user_id=user_id, withdrawable_balance=balance)


@router.get("/users/{user_id}/ledger", response_model=list[LedgerEntryOut])
def get_ledger(user_id: int, db: Session = Depends(get_db)):
    if UserRepository(db).get(user_id) is None:
        raise NotFoundError(f"User {user_id} not found.")
    entries = LedgerRepository(db).list_for_user(user_id)
    return [
        LedgerEntryOut(
            id=e.id,
            type=e.type.value,
            amount=e.amount,
            sale_id=e.sale_id,
            withdrawal_id=e.withdrawal_id,
            description=e.description,
            created_at=e.created_at,
        )
        for e in entries
    ]
