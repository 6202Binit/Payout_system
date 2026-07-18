# Low-Level Design — User Payout Management System

## 1. Problem Recap

- A **Sale** starts `pending`.
- A **pending** sale is eligible for a **10% advance payout**, exactly once — even if the advance job is triggered repeatedly.
- An admin later **reconciles** each sale to `approved` or `rejected`.
- At reconciliation, compute a **final settlement** that nets out any advance already paid.
- Users can withdraw **at most once every 24 hours**.
- If a withdrawal later **fails / is cancelled / is rejected**, the money must be **returned to the user's withdrawable balance**, and the user must be able to **retry the withdrawal**.

## 2. Entities & Relationships

```
User (1) ───< Sale (N)
User (1) ───  Wallet (1)
User (1) ───< WalletTransaction (N)      [ledger, append-only]
User (1) ───< Payout (N)                 [audit trail per sale event]
User (1) ───< WithdrawalRequest (N)
Sale (1) ───< Payout (N)                 [max 2 per sale: 1 advance + 1 final]
Brand (1) ───< Sale (N)
```

See `docs/ER_DIAGRAM.md` for the full field-level schema.

### Why separate `Payout` from `WalletTransaction`?

- **`Payout`** answers "what happened to *this sale*?" — business-facing, one row per (sale, event type).
- **`WalletTransaction`** answers "how did the *balance* move, and why?" — accounting-facing, append-only ledger, powers audits and balance reconstruction.

Keeping them separate means a bug or dispute about a sale's payout history doesn't require reverse-engineering it from raw ledger deltas, and the ledger doesn't need sale-specific columns.

## 3. Key Design Decisions & Trade-offs

### 3.1 Idempotent Advance Payout Job

**Problem:** the advance payout job may be triggered multiple times (cron retries, manual re-runs, concurrent workers). A sale must never be advanced twice.

**Solution:** a boolean guard column `Sale.advance_paid`, flipped via a single conditional UPDATE:

```sql
UPDATE sales SET advance_paid = 1, advance_amount = :amt, advance_paid_at = :now
WHERE id = :sale_id AND advance_paid = 0
```

The database guarantees only one caller can ever see `rowcount == 1` for a given row, even under concurrent execution — no application-level locking needed. A `UNIQUE(sale_id, type)` constraint on `Payout` is a second line of defense.

**Trade-off considered:** a distributed lock / job-run table (e.g. "advance job for date X already ran") was considered, but it doesn't protect against *partial* re-runs (job crashes after paying half the sales) — the per-row guard does, at lower complexity.

### 3.2 Reconciliation Idempotency

Reconciliation is a **one-time, irreversible business decision** (unlike the advance job, which is a repeatable "catch up on eligible sales" operation). So instead of a silent no-op on repeat, we **reject** any attempt to reconcile a sale that isn't `pending` anymore, with a clear error. This surfaces bugs (e.g. a caller retrying a reconciliation call that actually already succeeded) rather than silently swallowing them.

### 3.3 Money as `Decimal` / SQL `NUMERIC`, never `float`

Floats introduce rounding errors that compound across thousands of transactions. All monetary columns use `NUMERIC(12,2)`, and application code uses Python's `Decimal` with explicit `ROUND_HALF_UP` rounding for the 10% calculation.

### 3.4 Ledger-backed wallet (event sourcing) instead of a bare balance counter

`Wallet.balance` is a cached number, but every change is also recorded as an immutable `WalletTransaction` row (credit/debit, reason, reference). Benefits:
- Full audit trail ("why did the balance change on this date?").
- Balance can be recomputed from the ledger if the cached value is ever suspected to have drifted (e.g. after a bug).
- Supports future features like per-period statements without schema changes.

### 3.5 Negative wallet balances are allowed

**Scenario:** user is advanced ₹5 on a pending sale, withdraws it, and the sale is later rejected. The system now owes -₹5 back.

We allow the wallet balance to go negative rather than blocking the rejection or silently forgiving the debt. This mirrors how real affiliate/payout platforms handle clawbacks — the negative balance is settled against the user's *future* earnings. The alternative (blocking withdrawal of advance money until reconciliation) was rejected because it defeats the entire purpose of an "advance" payout, which is explicitly meant to give the user early access to funds before reconciliation.

*(Product policy question, not a code question: should users be allowed to withdraw when balance is negative? Currently no — `request_withdrawal` requires `balance >= amount`, so a negative balance simply blocks further withdrawals until future earnings bring it positive. This is a one-line policy switch if a different behavior is wanted.)*

### 3.6 24-Hour Withdrawal Cooldown vs. Failed-Payout Recovery

**Tension:** Question 2 requires that a user whose withdrawal failed can "initiate another withdrawal for that amount" — but Question 1's rule says only one withdrawal per 24 hours.

**Resolution:** the 24-hour cooldown is evaluated only against withdrawals in `initiated` or `completed` status. A withdrawal that ends up `failed` / `cancelled` / `rejected` is treated as if it never successfully consumed the user's daily withdrawal slot — because, from the user's point of view, no money actually left the system. This satisfies both rules without contradiction: a user genuinely only gets one *successful (or in-flight)* withdrawal per day, but a broken/failed attempt doesn't count against them.

**Idempotent reversal:** `WithdrawalRequest.reversed` ensures the recovery credit is applied exactly once per withdrawal, even if the status-update endpoint is called multiple times.

### 3.7 Why Flask + SQLAlchemy + SQLite (not a bigger framework)

The assignment allows Python; SQLite keeps the submission runnable with zero external setup (`pip install -r requirements.txt && python -m app.main`). The schema and service layer contain **no SQLite-specific logic** except one `with_for_update` branch — swapping `PAYOUT_DB_URL` to a Postgres/MySQL DSN is the only change needed for a production deployment where row-level locking (`SELECT ... FOR UPDATE`) matters under real concurrency.

## 4. Class / Module Design

```
app/
  models.py                     # SQLAlchemy ORM entities (User, Sale, Brand,
                                 #   Wallet, WalletTransaction, Payout,
                                 #   WithdrawalRequest) + enums
  database.py                   # engine/session factory
  services/
    wallet_service.py           # apply_ledger_entry() — single choke point
                                 #   for every balance mutation
    advance_payout_service.py   # run_advance_payout_job() — idempotent
    reconciliation_service.py   # reconcile_sale() — final settlement
    withdrawal_service.py       # request_withdrawal() — 24h rule
    recovery_service.py         # mark_withdrawal_outcome() — Question 2
  api/
    routes.py                   # Flask blueprint, thin HTTP layer only
  main.py                       # app factory
tests/                          # pytest, one file per service + integration
docs/                           # this file, ER diagram, API reference
```

Every service function takes a `session` explicitly (dependency injection) rather than importing a global session — this makes the whole service layer trivially unit-testable without spinning up Flask, and every write path funnels balance changes through `wallet_service.apply_ledger_entry`, so there is exactly one place in the codebase that can mutate a wallet balance.

## 5. Edge Cases Handled

| # | Edge case | Handling |
|---|---|---|
| 1 | Advance job runs twice / concurrently | Idempotent conditional UPDATE + unique constraint |
| 2 | Sale reconciled twice | Rejected with `InvalidReconciliationError` |
| 3 | Sale reconciled without ever receiving an advance | `advance_amount` defaults to 0; full earning becomes the final payout |
| 4 | Rejected sale's clawback exceeds current balance | Wallet allowed to go negative (documented trade-off) |
| 5 | Withdrawal requested with insufficient balance | Rejected with `WithdrawalError` |
| 6 | Second withdrawal within 24h | Rejected, with the exact next-allowed timestamp returned |
| 7 | Withdrawal fails/cancelled/rejected | Balance credited back, one-time via `reversed` flag |
| 8 | Same failed withdrawal marked failed twice | Second call rejected — no double credit |
| 9 | Rounding on 10% of odd amounts (e.g. ₹33) | `Decimal` + `ROUND_HALF_UP`, never float |
| 10 | Reconciling a non-existent sale / invalid status string | Explicit validation errors, HTTP 400 |

## 6. What I'd add for a real production system

- Postgres with `SELECT ... FOR UPDATE` (code already has the branch, just needs the DSN)
- Idempotency keys on the withdrawal-creation API (client-generated UUID) to protect against double-submits from flaky mobile clients
- An outbox/event table so "money settled" events can reliably notify a downstream payments provider
- Auth/roles (admin-only endpoints are currently unauthenticated — fine for an assignment, not for production)
- Pagination on the list endpoints
