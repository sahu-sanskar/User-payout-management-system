# Entity-Relationship Diagram

```mermaid
erDiagram
    USERS ||--o{ SALES : places
    USERS ||--o{ WITHDRAWALS : requests
    USERS ||--o{ LEDGER_ENTRIES : owns
    BRANDS ||--o{ SALES : sold_under
    SALES ||--o| ADVANCE_PAYOUTS : "advance (0..1)"
    SALES ||--o{ LEDGER_ENTRIES : "settlement/clawback"
    WITHDRAWALS ||--o{ LEDGER_ENTRIES : "withdrawal/reversal"
    WITHDRAWALS ||--o{ PAYOUT_EVENTS : "gateway callbacks (Q2)"

    USERS {
        bigint id PK
        text   email UK
        text   name
    }
    BRANDS {
        bigint id PK
        text   name UK
    }
    SALES {
        bigint      id PK
        bigint      user_id FK
        bigint      brand_id FK
        numeric     earning
        sale_status status
        timestamptz reconciled_at
    }
    ADVANCE_PAYOUTS {
        bigint  id PK
        bigint  sale_id FK "UNIQUE — one advance per sale"
        bigint  user_id FK
        numeric amount
        advance_payout_status status
    }
    WITHDRAWALS {
        bigint  id PK
        bigint  user_id FK
        numeric amount
        withdrawal_status status
        text    idempotency_key UK
        timestamptz requested_at
    }
    LEDGER_ENTRIES {
        bigint  id PK
        bigint  user_id FK
        bigint  sale_id FK "nullable"
        bigint  withdrawal_id FK "nullable"
        ledger_entry_type type
        numeric amount "signed"
    }
    PAYOUT_EVENTS {
        bigint  id PK
        bigint  withdrawal_id FK
        text    external_event_id "UNIQUE per withdrawal"
        withdrawal_status result
        jsonb   payload
    }
```

**Reading the money flow**

- `ADVANCE_PAYOUTS` = money already pushed to the user (auto job). Not withdrawable again.
- `LEDGER_ENTRIES` = the withdrawable balance. `balance = SUM(amount)`.
  - `approval_settlement` (+): `earning − advance`
  - `rejection_clawback` (−): `−advance`
  - `withdrawal` (−): user pulls funds
  - `withdrawal_reversal` (+): failed payout returned (Question 2)
