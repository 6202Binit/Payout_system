# API Reference

Base URL: `http://localhost:5000/api/v1`

All amounts are strings representing decimal values (e.g. `"4.00"`) to avoid
float precision issues in transit.

## Setup

### `POST /users`
```json
{ "userId": "john_doe", "name": "John Doe", "email": "john@example.com" }
```
→ `201 { "id": 1, "userId": "john_doe" }`

### `POST /brands`
```json
{ "name": "brand_1" }
```
→ `201 { "id": 1, "name": "brand_1" }`

### `POST /sales`
```json
{ "userId": "john_doe", "brand": "brand_1", "earning": 40, "status": "pending" }
```
→ `201 { "id": 1, "status": "pending" }`

## Advance Payout

### `POST /admin/advance-payout/run`
Body (optional): `{ "userId": "john_doe" }` — omit to run for all users.
Safe to call repeatedly / on a schedule — already-advanced sales are skipped.

→ `200 { "sales_advanced": 3, "total_advanced": "12.00" }`

## Reconciliation

### `POST /admin/sales/<sale_id>/reconcile`
```json
{ "status": "approved" }   // or "rejected"
```
→ `200`
```json
{
  "sale_id": 1,
  "new_status": "approved",
  "advance_paid": "4.00",
  "final_adjustment": "36.00",
  "wallet_balance": "40.00"
}
```
→ `400` if the sale was already reconciled or `status` is invalid.

## Wallet & Withdrawals

### `GET /users/<userId>/wallet`
→ `200 { "userId": "john_doe", "balance": "40.00" }`

### `POST /users/<userId>/withdrawals`
```json
{ "amount": 20 }
```
→ `201 { "id": 1, "status": "initiated", "amount": "20.00" }`
→ `400` if balance is insufficient, or another withdrawal was made in the
last 24 hours (error message includes the exact next-allowed timestamp).

### `POST /admin/withdrawals/<withdrawal_id>/status`
```json
{ "status": "failed" }   // or "cancelled" | "rejected" | "completed"
```
→ `200 { "id": 1, "status": "failed" }`

If the status is `failed` / `cancelled` / `rejected`, the withdrawal amount
is credited back to the user's wallet and they may immediately request a
new withdrawal (see `docs/LLD.md` §3.6).

## Read-only

### `GET /users/<userId>/sales`
### `GET /users/<userId>/payouts`

## Example: full flow (curl)

```bash
curl -X POST localhost:5000/api/v1/users -H 'Content-Type: application/json' \
  -d '{"userId":"john_doe","name":"John Doe"}'

curl -X POST localhost:5000/api/v1/brands -H 'Content-Type: application/json' \
  -d '{"name":"brand_1"}'

curl -X POST localhost:5000/api/v1/sales -H 'Content-Type: application/json' \
  -d '{"userId":"john_doe","brand":"brand_1","earning":40}'

curl -X POST localhost:5000/api/v1/admin/advance-payout/run

curl -X POST localhost:5000/api/v1/admin/sales/1/reconcile \
  -H 'Content-Type: application/json' -d '{"status":"approved"}'

curl localhost:5000/api/v1/users/john_doe/wallet

curl -X POST localhost:5000/api/v1/users/john_doe/withdrawals \
  -H 'Content-Type: application/json' -d '{"amount": 10}'
```
