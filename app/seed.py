"""Seed brands + the assignment's worked example (john_doe, 3 sales @ ₹40, brand_1).

Run:  python -m app.seed
"""
from .db import SessionLocal, init_db
from .repositories import BrandRepository, SaleRepository, UserRepository
from .utils import money

BRANDS = ["brand_1", "brand_2", "brand_3"]


def seed() -> None:
    init_db()
    db = SessionLocal()
    try:
        brands = BrandRepository(db)
        for name in BRANDS:
            if brands.get_by_name(name) is None:
                brands.create(name)

        users = UserRepository(db)
        user = users.get_by_handle("john_doe")
        if user is None:
            user = users.create("john_doe", "John Doe", "john@example.com")
        db.flush()

        sales = SaleRepository(db)
        if not sales.pending_without_advance():
            brand_1 = brands.get_by_name("brand_1")
            for _ in range(3):
                sales.create(user.id, brand_1.id, money(40))

        db.commit()
        print("Seeded: user 'john_doe' with 3 pending sales @ ₹40 (brand_1).")
        print("Next: POST /api/v1/admin/advance-payouts/run  (advance = ₹12)")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
