from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import NotFoundError
from ..repositories import BrandRepository, SaleRepository, UserRepository
from ..schemas import CreateSaleIn, ReconcileIn, ReconcileOut, SaleOut
from ..services import ReconciliationService
from ..utils import money

router = APIRouter(tags=["sales"])


@router.post("/sales", response_model=SaleOut, status_code=201)
def create_sale(body: CreateSaleIn, db: Session = Depends(get_db)):
    user = UserRepository(db).get_by_handle(body.user_id)
    if user is None:
        raise NotFoundError(f"User '{body.user_id}' not found.")
    brand = BrandRepository(db).get_by_name(body.brand)
    if brand is None:
        raise NotFoundError(f"Brand '{body.brand}' not found.")

    sale = SaleRepository(db).create(user.id, brand.id, money(body.earning))
    db.commit()
    return SaleOut(
        id=sale.id,
        user_id=user.handle,
        brand=brand.name,
        status=sale.status,
        earning=sale.earning,
    )


@router.post("/sales/{sale_id}/reconcile", response_model=ReconcileOut)
def reconcile_sale(sale_id: int, body: ReconcileIn, db: Session = Depends(get_db)):
    result = ReconciliationService(db).reconcile(sale_id, body.status)
    return ReconcileOut(**result)
