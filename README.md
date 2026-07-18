# User Payout Management System

A Low-Level Design + working implementation of an affiliate-sale payout
system: sales start `pending`, get a 10% advance, get reconciled to
`approved`/`rejected`, and settle a final payout — with idempotent jobs,
a 24-hour withdrawal cooldown, and failed-payout recovery.

📄 **Full design write-up:** [`docs/LLD.md`](docs/LLD.md)
📊 **ER diagram:** [`docs/ER_DIAGRAM.md`](docs/ER_DIAGRAM.md)
🔌 **API reference:** [`docs/API.md`](docs/API.md)

## Quick Start

```bash
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

# run the test suite (15 tests, includes the exact worked example from the
# assignment PDF)
pytest tests/ -v

# run the API server
python -m app.main
# -> http://localhost:5000
```

Try it:
```bash
curl -X POST localhost:5000/api/v1/users -H 'Content-Type: application/json' \
  -d '{"userId":"john_doe","name":"John Doe"}'
curl -X POST localhost:5000/api/v1/brands -H 'Content-Type: application/json' \
  -d '{"name":"brand_1"}'
curl -X POST localhost:5000/api/v1/sales -H 'Content-Type: application/json' \
  -d '{"userId":"john_doe","brand":"brand_1","earning":40}'
curl -X POST localhost:5000/api/v1/admin/advance-payout/run
curl localhost:5000/api/v1/users/john_doe/wallet
```

## Project Layout

```
app/
  models.py                     # DB schema (SQLAlchemy ORM)
  database.py                   # engine / session
  services/
    wallet_service.py           # ledger-backed balance mutations
    advance_payout_service.py   # idempotent 10% advance job
    reconciliation_service.py   # final payout calculation
    withdrawal_service.py       # 24h withdrawal rule
    recovery_service.py         # failed-payout recovery (Question 2)
  api/routes.py                 # Flask REST endpoints
  main.py                       # app factory / entrypoint
tests/                          # pytest — one file per service
docs/
  LLD.md                        # design decisions, trade-offs, edge cases
  ER_DIAGRAM.md                 # schema + relationships (mermaid)
  API.md                        # endpoint reference + curl examples
```

## What's implemented

- ✅ 10% advance payout, idempotent under repeated/concurrent job runs
- ✅ Reconciliation → final settlement (approved = earning − advance, rejected = −advance clawback)
- ✅ Reproduces the exact worked example from the assignment PDF (verified in `tests/test_advance_payout.py::test_example_scenario_from_assignment`)
- ✅ One withdrawal per 24 hours
- ✅ Failed/cancelled/rejected payout recovery — balance credited back, retry allowed
- ✅ Ledger-backed wallet (full audit trail, `Decimal`-safe money handling)
- ✅ 15 passing tests covering happy paths + edge cases (double-run jobs, double reconciliation, insufficient balance, negative balances, double-reversal)

## Design Decisions (short version — see docs/LLD.md for the full reasoning)

| Decision | Why |
|---|---|
| Idempotency via conditional `UPDATE ... WHERE advance_paid = 0` | Atomic at the DB row level, safe under concurrent job runs, no app-level locking needed |
| Reconciliation rejects re-attempts instead of silently no-op-ing | It's a one-time irreversible decision, not a repeatable job |
| Ledger table (`WalletTransaction`) backing the cached `Wallet.balance` | Full audit trail; balance can be reconstructed/verified independently |
| Wallet balance allowed to go negative | Models real clawback scenarios (advance withdrawn, then sale rejected) without blocking advances in the first place |
| 24h cooldown only counts `initiated`/`completed` withdrawals | Resolves the direct tension with Question 2 — a failed withdrawal shouldn't burn the user's daily slot |
| `Decimal` + `NUMERIC(12,2)` everywhere, never `float` | Money must never suffer floating-point rounding drift |

## Next Steps to Submit

1. `git init && git add . && git commit -m "Initial implementation"`
2. Create a **public** GitHub repo and push:
   ```bash
   git remote add origin https://github.com/<your-username>/payout-system.git
   git branch -M main
   git push -u origin main
   ```
3. Submit the repo URL as instructed in the assignment.
