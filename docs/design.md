# User Payout Management System — Low-Level Design (Q1 + Q2)

**Stack:** Python + FastAPI · PostgreSQL · SQLAlchemy (ORM) · pytest.

This document covers **both** assignment questions as one coherent system — Question 2
(failed-payout recovery, §4.4) is the failure branch of Question 1's withdrawal lifecycle.

---

## 1. Requirements recap

**Question 1 — payouts**
1. Every sale enters as `pending`.
2. The system pays a **10% advance** on pending sales — **exactly once per sale**, even if
   the advance job runs repeatedly.
3. An admin reconciles each sale to `approved` or `rejected`.
4. **Final payout** after reconciliation:
   - Approved: `earning − advance_already_paid` (e.g. 30 − 3 = 27).
   - Rejected: `−advance_already_paid` (clawback; e.g. −5).
5. A user may make **only one withdrawal per 24 hours**.

**Question 2 — failed-payout recovery** (§4.4)
6. When an initiated payout is later `cancelled` / `rejected` / `failed`, credit the amount
   back to the user's withdrawable balance and allow them to withdraw it again.

---

## 2. Mental model — an auditable money ledger

Every rupee that moves is an **immutable entry**. Balances are *derived* from entries, never
mutated in place. This single decision makes idempotency, auditing, and (later) failed-payout
recovery fall out naturally.

Two **distinct money flows**, deliberately kept separate:

| Flow | Direction | Tracked in | Who triggers |
|------|-----------|------------|--------------|
| **Advance payout** | system → user (auto) | `advance_payouts` | scheduled job |
| **Final payout / withdrawable balance** | user pulls | `ledger_entries` | reconciliation + user withdrawals |

**Why the advance is *not* in the withdrawable ledger:** the advance has already been
transferred out to the user. If it sat in the withdrawable balance the user could withdraw it
a second time. Keeping it in its own table keeps `withdrawable_balance = SUM(ledger_entries)`
correct by construction.

### Proving the model against the assignment example

3 sales @ ₹40, all pending → advance = 10% × 120 = **₹12** (₹4 each), transferred.

After reconcile (1 rejected, 2 approved) the ledger receives:

| Sale | Ledger entry | Amount |
|------|--------------|-------:|
| rejected | `rejection_clawback` | −4 |
| approved | `approval_settlement` (40 − 4) | +36 |
| approved | `approval_settlement` (40 − 4) | +36 |

`withdrawable_balance = −4 + 36 + 36 = ₹68` ✓
Total to user = advance ₹12 + final ₹68 = **₹80** = 2 × ₹40 approved. ✓

---

## 3. Entities & relationships

- **User** `1 ─ *` **Sale**
- **User** `1 ─ *` **Withdrawal**
- **User** `1 ─ *` **LedgerEntry**
- **Brand** `1 ─ *` **Sale**
- **Sale** `1 ─ 0..1` **AdvancePayout**
- **LedgerEntry** `* ─ 0..1` **Sale** (settlement/clawback entries)
- **LedgerEntry** `* ─ 0..1` **Withdrawal** (withdrawal/reversal entries)

See [`erd.md`](erd.md) for the diagram and [`schema.sql`](schema.sql) for the DDL.

---

## 4. Workflows

### 4.1 Advance payout job — `AdvancePayoutService.run_advance_job()`

```
for each sale WHERE status = 'pending' AND no advance_payout row exists:
    amount = round_half_up(sale.earning * 0.10)          # Decimal, not float
    INSERT INTO advance_payouts (sale_id, user_id, amount, status='pending')
        ON CONFLICT (sale_id) DO NOTHING                 # <-- idempotency
    initiate external transfer
    on success: status = 'transferred', transferred_at = now()
    on failure: status = 'failed'   (sale stays eligible; retried next run)
```

**Idempotency guarantee:** `advance_payouts.sale_id` is `UNIQUE`. A second insert for the same
sale fails at the database, so no amount of re-running the job can double-pay. This is
enforced structurally, not by checking-then-inserting (which races).

### 4.2 Reconciliation — `ReconciliationService.reconcile(sale_id, new_status)`

```
lock sale row; require sale.status == 'pending' else 409 (terminal state)
advance = advance_payouts.amount for this sale (0 if none transferred yet)
if new_status == 'approved':
    INSERT ledger_entry (sale_id, type='approval_settlement', amount = earning - advance)
elif new_status == 'rejected':
    INSERT ledger_entry (sale_id, type='rejection_clawback',  amount = -advance)
sale.status = new_status; sale.reconciled_at = now()
```

A **partial unique index** on `ledger_entries(sale_id)` where `type IN
('approval_settlement','rejection_clawback')` guarantees a sale contributes **one**
reconciliation entry, so a duplicate reconcile can never double-count.

### 4.3 Withdrawal — `WithdrawalService.request_withdrawal(user_id, amount, idempotency_key)`

```
BEGIN; SELECT ... FOR UPDATE on user            # serialize per-user
    if a non-failed withdrawal exists in the last 24h: 429
    if amount > get_withdrawable_balance(user):  400
    INSERT withdrawal (status='requested', idempotency_key)
    INSERT ledger_entry (withdrawal_id, type='withdrawal', amount = -amount)  # reserve funds
COMMIT
initiate external payout -> status transitions to 'processing'/'success'
```

Reserving funds (the negative ledger entry) at request time prevents a user from spending the
same balance twice across concurrent requests.

### 4.4 Payout callback & failed-payout recovery — `WithdrawalService.handle_payout_callback(...)`  *(Question 2)*

This is **Question 2**. Once a withdrawal has been initiated, the payment gateway later
confirms the outcome via a webhook. A payout can fail *after* the funds were reserved:
`cancelled`, `rejected`, or `failed`. In that case the reserved amount must be **credited
back** so the user can withdraw it again.

**Withdrawal state machine**
```
requested ──▶ processing ──▶ success            (terminal, money delivered)
                     │
                     └──▶ failed | cancelled | rejected ──▶ [reversed]
                          (append withdrawal_reversal (+amount) → balance restored)
```

**Handler logic (idempotent):**
```
on webhook(withdrawal_id, external_event_id, result):
    INSERT INTO payout_events (withdrawal_id, external_event_id, result)
        ON CONFLICT (withdrawal_id, external_event_id) DO NOTHING   # dedupe retries
    if no row inserted:  return  (duplicate webhook — already processed)

    lock withdrawal row
    if result == 'success':
        require status in (requested, processing);  status = 'success'
    if result in (failed, cancelled, rejected):
        require status not already terminal-success
        status = result
        INSERT ledger_entry (withdrawal_id, type='withdrawal_reversal',
                             amount = +original_amount)   # balance restored
```

**Why recovery is nearly free here:** because balance is a ledger sum, undoing a failed payout
is a *new* append (`withdrawal_reversal (+amount)`), never an edit or delete of the original
`withdrawal (−amount)` debit. The original debit stays for audit; the two entries net to zero;
the balance is automatically back to where it was and the user can withdraw again.

**Idempotency of recovery:** the `payout_events` unique key `(withdrawal_id,
external_event_id)` means a retried or duplicated webhook credits the balance **at most once**.
This is the Q2 analogue of the advance job's `UNIQUE(sale_id)` guarantee.

**24h quota:** a failed → reversed withdrawal does **not** consume the user's daily withdrawal
slot (the 24h check ignores failed/cancelled/rejected withdrawals), so recovery lets them
retry immediately.

### 4.5 Balance — `BalanceService.get_withdrawable_balance(user_id)`

`SELECT COALESCE(SUM(amount), 0) FROM ledger_entries WHERE user_id = :id`

---

## 5. Class design (layers)

```
API (FastAPI routers)
        │  request/response Pydantic schemas
Services (business rules)      <-- AdvancePayout, Reconciliation, Withdrawal, Balance
        │
Repositories (data access)     <-- Sale, AdvancePayout, Ledger, Withdrawal
        │
Models (SQLAlchemy ORM)        <-- User, Brand, Sale, AdvancePayout, LedgerEntry,
                                   Withdrawal, PayoutEvent
        │
PostgreSQL
```

**Enums:** `SaleStatus(pending|approved|rejected)`,
`AdvancePayoutStatus(pending|transferred|failed)`,
`LedgerEntryType(approval_settlement|rejection_clawback|withdrawal|withdrawal_reversal)`,
`WithdrawalStatus(requested|processing|success|failed|cancelled|rejected)`.

**Concurrency:** withdrawal creation runs under `SELECT ... FOR UPDATE` on the user row (or a
`SERIALIZABLE` transaction) so two concurrent requests cannot both pass the balance / 24h
check.

---

## 6. Edge cases & failure scenarios

| Scenario | Handling |
|----------|----------|
| Advance job re-run / runs concurrently | `UNIQUE(sale_id)` ⇒ at most one advance per sale |
| Reconcile an already-reconciled sale | `409`; terminal state + partial unique index ⇒ no dup entry |
| Reconcile before advance ran | advance = 0; approve pays full earning, reject is a no-op |
| Rounding of 10% | `Decimal`, round half-up, stored as minor units — never float |
| Negative withdrawable balance (mass rejections) | withdrawal blocked; deficit offsets future settlements (not silently clamped) |
| Withdrawal amount > balance | `400` |
| Second withdrawal within 24h | `429` |
| Advance transfer itself fails | advance_payout `failed`; sale remains eligible for retry |
| Concurrent withdrawals | per-user lock prevents double-spend and double-daily-withdrawal |
| Failed withdrawal & the 24h quota | a *reversed* (failed) withdrawal does **not** consume the daily quota |
| **(Q2)** Duplicate / late payout webhook | `payout_events` unique `(withdrawal_id, external_event_id)` ⇒ balance credited at most once |
| **(Q2)** Callback for an already-`success` withdrawal | rejected as an invalid transition; no ledger change |
| **(Q2)** Unknown / partial gateway status | withdrawal stays `processing`, no ledger change, flagged for ops |
| **(Q2)** Failed payout recovery | append `withdrawal_reversal (+amount)`; balance restored, 24h slot freed, user re-withdraws |

---

## 7. Key design decisions & trade-offs

- **Ledger as source of truth vs. a mutable `balance` column** — chose the ledger for
  auditability and to make the Q2 reversal trivial (just append an entry). Trade-off: balance
  is a `SUM`; if read volume demands it, cache a `balance` column updated in the same
  transaction, or use a materialized view.
- **Advance kept out of the withdrawable ledger** — keeps the balance correct because the
  advance has already left the system. Trade-off: two places to see "all money to the user";
  mitigate with a unified `transactions` read-view.
- **Idempotency via DB constraints, not application checks** — `UNIQUE(sale_id)`, the partial
  unique index, and `withdrawals.idempotency_key` are race-safe by construction; check-then-act
  in application code is not.
- **Money as `Decimal` / integer minor units, never float** — avoids rounding drift on the
  10% calculation.
- **Sale status is a terminal state machine** (`pending → approved | rejected`) —
  reconciliation is naturally idempotent and auditable.
- **(Q2) Recovery by reversal, not mutation** — a failed payout is undone by appending a
  `withdrawal_reversal` entry, never by editing/deleting the original debit. Keeps a complete
  audit trail and makes the operation idempotent when paired with `payout_events`. Trade-off:
  the ledger holds both the debit and its reversal (they net to zero) rather than "cleaning up"
  — intentional, since financial systems must show what happened, not just the end state.
- **(Q2) Webhook idempotency via an event log** (`payout_events`) rather than trusting the
  gateway to deliver exactly once — gateways retry, so at-least-once delivery is assumed and
  deduped at the DB.

---

## 8. Testing

The acceptance tests in `tests/test_acceptance.py` verify the assignment end to end:

- advance job → total advance = **₹12** (₹4 per sale), not counted in the withdrawable balance;
- advance job re-run → no duplicate advances (one per sale);
- reconcile 1 rejected + 2 approved → withdrawable balance = **₹68**;
- reconciling an already-reconciled sale → `409`;
- withdrawal above balance → `400`; a second withdrawal within 24h → `429`;
- **(Q2)** failed payout callback → balance restored, 24h slot freed, re-withdrawal allowed;
  a duplicate webhook credits nothing.
