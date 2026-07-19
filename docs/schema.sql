-- User Payout Management System — PostgreSQL schema (Question 1)
-- Money is stored as NUMERIC(12,2). Never use floating point for money.

CREATE TYPE sale_status            AS ENUM ('pending', 'approved', 'rejected');
CREATE TYPE advance_payout_status  AS ENUM ('pending', 'transferred', 'failed');
CREATE TYPE ledger_entry_type      AS ENUM ('approval_settlement', 'rejection_clawback',
                                            'withdrawal', 'withdrawal_reversal');
CREATE TYPE withdrawal_status      AS ENUM ('requested', 'processing', 'success',
                                            'failed', 'cancelled', 'rejected');

CREATE TABLE users (
    id         BIGSERIAL PRIMARY KEY,
    handle     TEXT NOT NULL UNIQUE,          -- affiliate handle, e.g. 'john_doe'
    name       TEXT,
    email      TEXT UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE brands (
    id   BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE          -- seeded: brand_1, brand_2, brand_3
);

CREATE TABLE sales (
    id            BIGSERIAL PRIMARY KEY,
    user_id       BIGINT NOT NULL REFERENCES users(id),
    brand_id      BIGINT NOT NULL REFERENCES brands(id),
    earning       NUMERIC(12,2) NOT NULL CHECK (earning >= 0),
    status        sale_status NOT NULL DEFAULT 'pending',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    reconciled_at TIMESTAMPTZ
);
CREATE INDEX idx_sales_user_status ON sales (user_id, status);
CREATE INDEX idx_sales_status      ON sales (status);   -- advance-job scan

-- One advance per sale: the UNIQUE(sale_id) is the core idempotency guarantee.
CREATE TABLE advance_payouts (
    id             BIGSERIAL PRIMARY KEY,
    sale_id        BIGINT NOT NULL UNIQUE REFERENCES sales(id),
    user_id        BIGINT NOT NULL REFERENCES users(id),
    amount         NUMERIC(12,2) NOT NULL CHECK (amount >= 0),
    status         advance_payout_status NOT NULL DEFAULT 'pending',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    transferred_at TIMESTAMPTZ
);

CREATE TABLE withdrawals (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id),
    amount          NUMERIC(12,2) NOT NULL CHECK (amount > 0),
    status          withdrawal_status NOT NULL DEFAULT 'requested',
    idempotency_key TEXT NOT NULL UNIQUE,     -- dedupes retried requests
    requested_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at    TIMESTAMPTZ,
    failure_reason  TEXT
);
CREATE INDEX idx_withdrawals_user_time ON withdrawals (user_id, requested_at);  -- 24h check

-- Source of truth for withdrawable balance: immutable, append-only, signed amounts.
CREATE TABLE ledger_entries (
    id            BIGSERIAL PRIMARY KEY,
    user_id       BIGINT NOT NULL REFERENCES users(id),
    sale_id       BIGINT REFERENCES sales(id),
    withdrawal_id BIGINT REFERENCES withdrawals(id),
    type          ledger_entry_type NOT NULL,
    amount        NUMERIC(12,2) NOT NULL,     -- signed: + credit / - debit
    description   TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_ledger_user ON ledger_entries (user_id);

-- Reconciliation idempotency: a sale contributes at most ONE settlement/clawback entry.
CREATE UNIQUE INDEX uq_ledger_reconcile_per_sale
    ON ledger_entries (sale_id)
    WHERE type IN ('approval_settlement', 'rejection_clawback');

-- (Q2) Payment-gateway event log. Makes failed-payout recovery idempotent: a retried or
-- duplicated webhook is deduped by the unique (withdrawal_id, external_event_id), so the
-- balance is credited back at most once.
CREATE TABLE payout_events (
    id                BIGSERIAL PRIMARY KEY,
    withdrawal_id     BIGINT NOT NULL REFERENCES withdrawals(id),
    external_event_id TEXT NOT NULL,          -- id from the gateway webhook
    result            withdrawal_status NOT NULL,   -- success|failed|cancelled|rejected
    payload           JSONB,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (withdrawal_id, external_event_id)
);

-- withdrawable_balance(user) = COALESCE(SUM(amount),0) FROM ledger_entries WHERE user_id = ?
