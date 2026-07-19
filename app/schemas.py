from datetime import datetime
from decimal import Decimal
from typing import Annotated, Optional

from pydantic import BaseModel, ConfigDict, PlainSerializer
from pydantic.alias_generators import to_camel

from .enums import SaleStatus, WithdrawalStatus

# Money serialized as a fixed 2-dp string (e.g. "40.00") to avoid float precision loss.
Money = Annotated[
    Decimal, PlainSerializer(lambda v: f"{v:.2f}", return_type=str, when_used="json")
]


class Schema(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, from_attributes=True
    )


# ---- requests ----
class CreateUserIn(Schema):
    handle: str
    name: Optional[str] = None
    email: Optional[str] = None


class CreateSaleIn(Schema):
    user_id: str          # affiliate handle, e.g. "john_doe"
    brand: str            # brand name, e.g. "brand_1"
    earning: Decimal


class ReconcileIn(Schema):
    status: SaleStatus


class WithdrawIn(Schema):
    amount: Decimal
    idempotency_key: str


class CallbackIn(Schema):
    event_id: str
    status: WithdrawalStatus
    reason: Optional[str] = None


# ---- responses ----
class UserOut(Schema):
    id: int
    handle: str
    name: Optional[str] = None
    email: Optional[str] = None


class SaleOut(Schema):
    id: int
    user_id: str
    brand: str
    status: SaleStatus
    earning: Money


class AdvanceRunOut(Schema):
    scanned: int
    advances_created: int
    skipped: int
    total_transferred: Money


class ReconcileOut(Schema):
    sale_id: int
    status: str
    advance_paid: Money
    ledger_amount: Money


class BalanceOut(Schema):
    user_id: int
    withdrawable_balance: Money


class WithdrawalOut(Schema):
    id: int
    amount: Money
    status: str


class CallbackOut(Schema):
    id: int
    status: str
    processed: bool
    balance_restored: Optional[Money] = None


class LedgerEntryOut(Schema):
    id: int
    type: str
    amount: Money
    sale_id: Optional[int] = None
    withdrawal_id: Optional[int] = None
    description: Optional[str] = None
    created_at: datetime
