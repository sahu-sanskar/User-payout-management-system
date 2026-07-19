import os

# Use an isolated SQLite file for tests. Must be set before importing the app.
os.environ["DATABASE_URL"] = "sqlite:///./test_payouts.db"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402,F401  (register mappers)
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402

API = "/api/v1"
BRANDS = ["brand_1", "brand_2", "brand_3"]


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    # Seed the fixed brand set.
    db = SessionLocal()
    for name in BRANDS:
        db.add(models.Brand(name=name))
    db.commit()
    db.close()

    with TestClient(app) as c:
        yield c

    Base.metadata.drop_all(bind=engine)


# ---- helpers -----------------------------------------------------------------
def create_user(client, handle="john_doe"):
    r = client.post(
        f"{API}/users",
        json={"handle": handle, "name": "John", "email": f"{handle}@ex.com"},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def create_sale(client, handle="john_doe", earning=40, brand="brand_1"):
    r = client.post(
        f"{API}/sales",
        json={"userId": handle, "brand": brand, "earning": earning},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def balance(client, user_id):
    r = client.get(f"{API}/users/{user_id}/balance")
    assert r.status_code == 200, r.text
    return r.json()["withdrawableBalance"]


def run_advance(client):
    r = client.post(f"{API}/admin/advance-payouts/run")
    assert r.status_code == 200, r.text
    return r.json()


def reconcile(client, sale_id, status):
    return client.post(f"{API}/sales/{sale_id}/reconcile", json={"status": status})
