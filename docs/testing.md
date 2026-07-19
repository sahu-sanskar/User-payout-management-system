# Testing

## 1. Automated tests

```bash
source .venv/bin/activate
pytest -v
```

Expected: **6 passed**.

| Test | Verifies |
|------|----------|
| `test_advance_is_12_and_not_in_withdrawable_balance` | advance = 10% × ₹120 = ₹12; not added to withdrawable balance |
| `test_advance_job_is_idempotent` | re-running the advance job creates no duplicates (one advance per sale) |
| `test_final_payout_is_68` | reconcile 1 rejected + 2 approved → balance ₹68 |
| `test_reconcile_twice_conflicts` | reconciling an already-reconciled sale → `409` |
| `test_withdrawal_rules` | withdrawal > balance → `400`; second within 24h → `429` |
| `test_q2_failed_payout_recovery` | failed callback restores balance; duplicate webhook credits nothing |

## 2. Manual end-to-end walkthrough

```bash
source .venv/bin/activate
python -m app.seed                     # user 'john_doe' + 3 pending sales @ ₹40 (brand_1)
uvicorn app.main:app --port 8000
```

Base URL `http://localhost:8000/api/v1`. Seeded IDs: user `1`, sales `1,2,3`.
Run the steps in order.

| # | Request | Input body | Expected response | HTTP |
|---|---------|-----------|-------------------|------|
| 1 | `POST /admin/advance-payouts/run` | — | `{"scanned":3,"advancesCreated":3,"skipped":0,"totalTransferred":"12.00"}` | 200 |
| 2 | `POST /admin/advance-payouts/run` (re-run) | — | `{"scanned":0,"advancesCreated":0,"skipped":0,"totalTransferred":"0.00"}` | 200 |
| 3 | `POST /sales/1/reconcile` | `{"status":"rejected"}` | `{"saleId":1,"status":"rejected","advancePaid":"4.00","ledgerAmount":"-4.00"}` | 200 |
| 4 | `POST /sales/2/reconcile` | `{"status":"approved"}` | `{"saleId":2,"status":"approved","advancePaid":"4.00","ledgerAmount":"36.00"}` | 200 |
| 5 | `POST /sales/3/reconcile` | `{"status":"approved"}` | `{"saleId":3,"status":"approved","advancePaid":"4.00","ledgerAmount":"36.00"}` | 200 |
| 6 | `GET /users/1/balance` | — | `{"userId":1,"withdrawableBalance":"68.00"}` | 200 |
| 7 | `POST /sales/1/reconcile` (again) | `{"status":"approved"}` | `{"error":"conflict",...}` | 409 |
| 8 | `POST /users/1/withdrawals` | `{"amount":100,"idempotencyKey":"k-over"}` | `{"error":"insufficient_balance",...}` | 400 |
| 9 | `POST /users/1/withdrawals` | `{"amount":68,"idempotencyKey":"k-1"}` | `{"id":1,"amount":"68.00","status":"requested"}` | 201 |
| 10 | `POST /users/1/withdrawals` (within 24h) | `{"amount":1,"idempotencyKey":"k-2"}` | `{"error":"withdrawal_rate_limited",...}` | 429 |
| 11 | `GET /users/1/balance` | — | `{"userId":1,"withdrawableBalance":"0.00"}` | 200 |
| 12 | `POST /withdrawals/1/callback` | `{"eventId":"evt-1","status":"failed","reason":"bank_rejected"}` | `{"id":1,"status":"failed","processed":true,"balanceRestored":"68.00"}` | 200 |
| 13 | `POST /withdrawals/1/callback` (duplicate) | `{"eventId":"evt-1","status":"failed"}` | `{"id":1,"status":"failed","processed":false,"balanceRestored":null}` | 200 |
| 14 | `GET /users/1/balance` | — | `{"userId":1,"withdrawableBalance":"68.00"}` | 200 |
