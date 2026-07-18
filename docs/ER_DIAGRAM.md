# Entity-Relationship Diagram

```mermaid
erDiagram
    USER ||--o{ SALE : "makes"
    USER ||--|| WALLET : "has"
    USER ||--o{ WALLET_TRANSACTION : "ledger"
    USER ||--o{ PAYOUT : "receives"
    USER ||--o{ WITHDRAWAL_REQUEST : "requests"
    BRAND ||--o{ SALE : "sold via"
    SALE ||--o{ PAYOUT : "generates"

    USER {
        int id PK
        string external_id UK "e.g. john_doe"
        string name
        string email
        datetime created_at
    }

    BRAND {
        int id PK
        string name UK
    }

    SALE {
        int id PK
        int user_id FK
        int brand_id FK
        numeric earning
        enum status "pending/approved/rejected"
        bool advance_paid
        numeric advance_amount
        datetime advance_paid_at
        datetime reconciled_at
        datetime created_at
    }

    WALLET {
        int id PK
        int user_id FK "UK"
        numeric balance "can be negative"
        datetime updated_at
    }

    WALLET_TRANSACTION {
        int id PK
        int user_id FK
        enum entry_type "credit/debit"
        numeric amount
        numeric balance_after
        string reason
        string reference_type "sale/withdrawal"
        int reference_id
        datetime created_at
    }

    PAYOUT {
        int id PK
        int user_id FK
        int sale_id FK
        enum type "advance/final"
        numeric amount "signed"
        enum status
        datetime created_at
    }

    WITHDRAWAL_REQUEST {
        int id PK
        int user_id FK
        numeric amount
        enum status "initiated/completed/failed/cancelled/rejected"
        bool reversed
        datetime created_at
        datetime updated_at
    }
```

## Indexes

- `sales(user_id, status)` — advance payout job scans pending sales per user
- `sales(status)` — global scan for the advance job
- `wallet_transactions(user_id)` — statement/audit queries
- `withdrawal_requests(user_id)` — 24h cooldown lookups (`user_id`, `created_at desc`)
- `payouts(sale_id, type)` UNIQUE — hard guarantee against double advance/final payouts per sale

## Why a separate `WALLET_TRANSACTION` ledger instead of just `WALLET.balance`?

Event sourcing the balance changes means the system can answer "why is this balance what it is" and "what changed on date X" without any extra bookkeeping — every mutation to `WALLET.balance` happens in the same DB transaction as a `WALLET_TRANSACTION` insert (see `app/services/wallet_service.py::apply_ledger_entry`), so the two can never drift.
