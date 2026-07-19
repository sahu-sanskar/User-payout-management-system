# API Reference (Question 1)

Base URL: `/api/v1`. All money fields are decimal strings (e.g. `"40.00"`).

| Method | Path | Purpose | Notable errors |
|--------|------|---------|----------------|
| POST | `/users` | Create a user | `409` email exists |
| POST | `/sales` | Ingest a sale (defaults to `pending`) | `404` user/brand |
| POST | `/admin/advance-payouts/run` | Trigger the advance-payout job (idempotent) | — |
| POST | `/sales/{id}/reconcile` | Admin sets `approved`/`rejected` | `409` already reconciled |
| GET | `/users/{id}/balance` | Withdrawable balance | `404` |
| GET | `/users/{id}/ledger` | Full audit trail of entries | `404` |
| POST | `/users/{id}/withdrawals` | Request a withdrawal | `400` > balance · `429` 24h limit |
| GET | `/withdrawals/{id}` | Withdrawal status | `404` |
| POST | `/withdrawals/{id}/callback` | Payment-gateway webhook → success/fail **(Q2)** | — |

---

## Selected request/response shapes

### POST `/sales`
```json
// request
{ "userId": "john_doe", "brand": "brand_1", "earning": 40 }
// response 201
{ "id": 101, "userId": "john_doe", "brand": "brand_1", "status": "pending", "earning": "40.00" }
```

### POST `/admin/advance-payouts/run`
```json
// response 200 — safe to call repeatedly; already-paid sales are skipped
{ "scanned": 3, "advancesCreated": 3, "skipped": 0, "totalTransferred": "12.00" }
```

### POST `/sales/{id}/reconcile`
```json
// request
{ "status": "approved" }
// response 200
{ "saleId": 101, "status": "approved", "advancePaid": "4.00", "ledgerAmount": "36.00" }
```

### GET `/users/{id}/balance`
```json
{ "userId": "john_doe", "withdrawableBalance": "68.00" }
```

### POST `/users/{id}/withdrawals`
```json
// request  (Idempotency-Key header or body key dedupes retries)
{ "amount": 68, "idempotencyKey": "req-2026-07-18-abc" }
// response 201
{ "id": 5, "amount": "68.00", "status": "requested" }
// response 429 — one withdrawal per 24h
{ "error": "withdrawal_rate_limited", "retryAfterSeconds": 71640 }
```

### POST `/withdrawals/{id}/callback`  (Question 2 — failed-payout recovery)
Payment-gateway webhook confirming the payout outcome. **Idempotent**: deduped on
`(withdrawalId, eventId)` via `payout_events`, so a retried webhook credits the balance at
most once.
```json
// request
{ "eventId": "evt_9f3", "status": "failed", "reason": "bank_rejected" }
// effect: withdrawal -> failed; ledger gets withdrawal_reversal (+amount); balance restored;
//         24h slot freed so the user can withdraw again
// response 200
{ "id": 5, "status": "failed", "balanceRestored": "68.00", "processed": true }

// duplicate webhook (same eventId) -> no double credit
{ "id": 5, "status": "failed", "processed": false }

// callback for an already-successful withdrawal -> 409 invalid transition
```
