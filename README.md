# User Payout Management System

Low-Level Design **and implementation** of a system that manages affiliate-sale payouts:
proactive **advance payouts**, admin **reconciliation**, **final payout** calculation,
rate-limited **withdrawals** (Q1), and **failed-payout recovery** (Q2).

> **Stack:** Python + FastAPI + PostgreSQL + SQLAlchemy + pytest.
> Both assignment questions are treated as **one coherent system** — Q2 is the failure branch
> of Q1's withdrawal lifecycle (same tables, same ledger).

## Problem in one paragraph

A sale enters as `pending`. The system transfers a **10% advance** on pending sales
(exactly once per sale, no matter how often the job runs). An admin later reconciles each
sale to `approved` or `rejected`. The system then computes a **final payout** that credits
the remaining earnings for approved sales and claws back the advance for rejected ones.
Users withdraw their resulting balance, at most **once per 24 hours**. If a payout later
fails, cancels, or is rejected, the amount is **credited back** and can be withdrawn again (Q2).

### Worked example (from the assignment)

| Sale | Earning | Advance paid | Final adjustment |
|------|--------:|-------------:|-----------------:|
| Rejected | ₹40 | ₹4 | **−₹4** |
| Approved | ₹40 | ₹4 | **+₹36** |
| Approved | ₹40 | ₹4 | **+₹36** |

- Advance payout = 10% × ₹120 = **₹12**
- Final payout = −4 + 36 + 36 = **₹68**
- Sanity check: advance ₹12 + final ₹68 = **₹80** = the two approved sales. ✓

## Documents

| Doc | Contents |
|-----|----------|
| [`docs/design.md`](docs/design.md) | Full LLD (Q1+Q2): model, flows, classes, edge cases, trade-offs |
| [`docs/schema.sql`](docs/schema.sql) | PostgreSQL DDL with constraints & indexes |
| [`docs/erd.md`](docs/erd.md) | Entity-relationship diagram (Mermaid) |
| [`docs/api.md`](docs/api.md) | REST API reference |
| [`docs/testing.md`](docs/testing.md) | How to test: automated suite + manual end-to-end walkthrough |

## Core idea

The system is a **money ledger**: every rupee movement is an immutable entry and the
withdrawable balance is *derived* (`SUM(ledger_entries.amount)`), never hand-edited.
Idempotency is enforced by **database constraints**, not hopeful application checks:

- `advance_payouts.sale_id` is `UNIQUE` → an advance is paid at most once per sale.
- A partial unique index on `ledger_entries(sale_id)` → a sale is reconciled at most once.
- `withdrawals.idempotency_key` is `UNIQUE` → retried withdrawal requests don't double-pay.
- `payout_events(withdrawal_id, external_event_id)` is `UNIQUE` → a retried failure webhook
  credits the balance back at most once (Q2).

## Deliverables traceability

Maps every assignment requirement to where it is satisfied, so it can be checked at a glance.

| Assignment requirement | Where |
|------------------------|-------|
| **Q1** Advance = 10%, paid once per sale | `design.md` §4.1; `schema.sql` `advance_payouts.sale_id UNIQUE` |
| **Q1** Final payout: approved = earning − advance | `design.md` §4.2; `services/reconciliation_service.py` |
| **Q1** Final payout: rejected = −advance (clawback) | `design.md` §4.2; `services/reconciliation_service.py` |
| **Q1** One withdrawal / 24h | `design.md` §4.3; `services/withdrawal_service.py` |
| **Q2** Credit back cancelled/rejected/failed payout | `design.md` §4.4; `services/withdrawal_service.py` |
| **Q2** Allow re-withdrawal of recovered amount | `design.md` §4.4 (24h slot freed) |
| Deliverable 1 — LLD | `docs/design.md` |
| Deliverable 2 — DB schema + relationships | `docs/schema.sql`, `docs/erd.md` |
| Deliverable 3 — Class design | `docs/design.md` §5; `app/models.py`, `app/services/` |
| Deliverable 4 — APIs / endpoints | `docs/api.md`; `app/routers/` |
| Deliverable 5 — Edge cases & failures | `docs/design.md` §6 |
| Deliverable 6 — Working implementation | `app/` + `tests/` |
| Deliverable 7 — Design decisions & trade-offs | `docs/design.md` §7 |

## How to run

The schema is created automatically on startup, so setup is minimal.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python -m app.seed              # seed brands + the assignment example
uvicorn app.main:app --reload   # API + Swagger UI at http://localhost:8000/docs
pytest                          # acceptance tests (advance ₹12, final ₹68, Q2, ...)
```

By default the app uses a local SQLite file (zero setup). To run against PostgreSQL, start
it with `docker-compose up -d` and set `DATABASE_URL` in `.env` to the Postgres line shown in
[`.env.example`](.env.example).

For a full step-by-step verification (inputs and expected outputs for every endpoint), see
[`docs/testing.md`](docs/testing.md).
