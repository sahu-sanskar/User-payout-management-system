"""Acceptance tests — these ARE the proof the design matches the assignment."""
from sqlalchemy import func, select

from app import models
from app.db import SessionLocal

from .conftest import (
    API,
    balance,
    create_sale,
    create_user,
    reconcile,
    run_advance,
)


def _advance_count():
    db = SessionLocal()
    try:
        return db.scalar(select(func.count()).select_from(models.AdvancePayout))
    finally:
        db.close()


def test_advance_is_12_and_not_in_withdrawable_balance(client):
    uid = create_user(client)
    for _ in range(3):
        create_sale(client, earning=40)

    result = run_advance(client)
    assert result["advancesCreated"] == 3
    assert result["totalTransferred"] == "12.00"        # 10% of ₹120
    # Advance is transferred out, so it is NOT part of the withdrawable balance.
    assert balance(client, uid) == "0.00"


def test_advance_job_is_idempotent(client):
    create_user(client)
    for _ in range(3):
        create_sale(client, earning=40)

    run_advance(client)
    second = run_advance(client)                          # re-run
    assert second["advancesCreated"] == 0
    assert second["totalTransferred"] == "0.00"
    assert _advance_count() == 3                          # still one advance per sale


def test_final_payout_is_68(client):
    uid = create_user(client)
    s1 = create_sale(client, earning=40)
    s2 = create_sale(client, earning=40)
    s3 = create_sale(client, earning=40)
    run_advance(client)                                   # ₹4 advance each

    assert reconcile(client, s1, "rejected").status_code == 200   # -4
    assert reconcile(client, s2, "approved").status_code == 200   # +36
    assert reconcile(client, s3, "approved").status_code == 200   # +36

    assert balance(client, uid) == "68.00"                # -4 + 36 + 36


def test_reconcile_twice_conflicts(client):
    create_user(client)
    s1 = create_sale(client, earning=40)
    run_advance(client)

    assert reconcile(client, s1, "approved").status_code == 200
    assert reconcile(client, s1, "rejected").status_code == 409   # terminal state


def test_withdrawal_rules(client):
    uid = create_user(client)
    sales = [create_sale(client, earning=40) for _ in range(3)]
    run_advance(client)
    reconcile(client, sales[0], "rejected")
    reconcile(client, sales[1], "approved")
    reconcile(client, sales[2], "approved")
    assert balance(client, uid) == "68.00"

    # over-balance withdrawal → 400
    r = client.post(
        f"{API}/users/{uid}/withdrawals",
        json={"amount": 100, "idempotencyKey": "k-over"},
    )
    assert r.status_code == 400

    # valid withdrawal → 201
    r = client.post(
        f"{API}/users/{uid}/withdrawals",
        json={"amount": 68, "idempotencyKey": "k-1"},
    )
    assert r.status_code == 201

    # second withdrawal within 24h → 429
    r = client.post(
        f"{API}/users/{uid}/withdrawals",
        json={"amount": 1, "idempotencyKey": "k-2"},
    )
    assert r.status_code == 429


def test_q2_failed_payout_recovery(client):
    uid = create_user(client)
    sales = [create_sale(client, earning=40) for _ in range(3)]
    run_advance(client)
    reconcile(client, sales[0], "rejected")
    reconcile(client, sales[1], "approved")
    reconcile(client, sales[2], "approved")
    assert balance(client, uid) == "68.00"

    # withdraw everything
    r = client.post(
        f"{API}/users/{uid}/withdrawals",
        json={"amount": 68, "idempotencyKey": "w-1"},
    )
    wid = r.json()["id"]
    assert balance(client, uid) == "0.00"

    # payout fails → balance credited back
    cb = client.post(
        f"{API}/withdrawals/{wid}/callback",
        json={"eventId": "evt-1", "status": "failed", "reason": "bank_rejected"},
    )
    assert cb.status_code == 200
    assert cb.json()["processed"] is True
    assert cb.json()["balanceRestored"] == "68.00"
    assert balance(client, uid) == "68.00"

    # duplicate webhook → no double credit
    dup = client.post(
        f"{API}/withdrawals/{wid}/callback",
        json={"eventId": "evt-1", "status": "failed"},
    )
    assert dup.json()["processed"] is False
    assert balance(client, uid) == "68.00"

    # failed withdrawal freed the 24h slot → user can withdraw again
    r2 = client.post(
        f"{API}/users/{uid}/withdrawals",
        json={"amount": 68, "idempotencyKey": "w-2"},
    )
    assert r2.status_code == 201
    assert balance(client, uid) == "0.00"
