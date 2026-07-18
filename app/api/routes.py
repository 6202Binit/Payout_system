from decimal import Decimal
from flask import Blueprint, request, jsonify

from app.database import SessionLocal
from app.models import User, Brand, Sale, SaleStatus, WithdrawalRequest, Payout
from app.services.advance_payout_service import run_advance_payout_job
from app.services.reconciliation_service import reconcile_sale, InvalidReconciliationError
from app.services.withdrawal_service import request_withdrawal, WithdrawalError
from app.services.recovery_service import mark_withdrawal_outcome, RecoveryError
from app.services.wallet_service import get_or_create_wallet

api = Blueprint("api", __name__)


def _session():
    return SessionLocal()




@api.post("/users")
def create_user():
    data = request.get_json(force=True)
    session = _session()
    user = User(external_id=data["userId"], name=data.get("name", data["userId"]),
                email=data.get("email"))
    session.add(user)
    session.commit()
    return jsonify({"id": user.id, "userId": user.external_id}), 201


@api.post("/brands")
def create_brand():
    data = request.get_json(force=True)
    session = _session()
    brand = Brand(name=data["name"])
    session.add(brand)
    session.commit()
    return jsonify({"id": brand.id, "name": brand.name}), 201


@api.post("/sales")
def create_sale():
    data = request.get_json(force=True)
    session = _session()
    user = session.query(User).filter_by(external_id=data["userId"]).one()
    brand = session.query(Brand).filter_by(name=data["brand"]).one()
    sale = Sale(
        user_id=user.id, brand_id=brand.id,
        earning=Decimal(str(data["earning"])),
        status=SaleStatus(data.get("status", "pending")),
    )
    session.add(sale)
    session.commit()
    return jsonify({"id": sale.id, "status": sale.status.value}), 201


# Advance payout

@api.post("/admin/advance-payout/run")
def run_advance_payout():
    data = request.get_json(silent=True) or {}
    session = _session()
    user_id = None
    if "userId" in data:
        user = session.query(User).filter_by(external_id=data["userId"]).one()
        user_id = user.id
    result = run_advance_payout_job(session, user_id=user_id)
    return jsonify(result)


# Reconciliation

@api.post("/admin/sales/<int:sale_id>/reconcile")
def reconcile(sale_id):
    data = request.get_json(force=True)
    session = _session()
    try:
        result = reconcile_sale(session, sale_id, data["status"])
        return jsonify(result)
    except InvalidReconciliationError as e:
        return jsonify({"error": str(e)}), 400



# Wallet / withdrawals


@api.get("/users/<user_external_id>/wallet")
def get_wallet(user_external_id):
    session = _session()
    user = session.query(User).filter_by(external_id=user_external_id).one()
    wallet = get_or_create_wallet(session, user.id)
    session.commit()
    return jsonify({"userId": user_external_id, "balance": str(wallet.balance)})


@api.post("/users/<user_external_id>/withdrawals")
def create_withdrawal(user_external_id):
    data = request.get_json(force=True)
    session = _session()
    user = session.query(User).filter_by(external_id=user_external_id).one()
    try:
        withdrawal = request_withdrawal(session, user.id, Decimal(str(data["amount"])))
        return jsonify({
            "id": withdrawal.id, "status": withdrawal.status.value,
            "amount": str(withdrawal.amount)
        }), 201
    except WithdrawalError as e:
        return jsonify({"error": str(e)}), 400


@api.post("/admin/withdrawals/<int:withdrawal_id>/status")
def update_withdrawal_status(withdrawal_id):
    data = request.get_json(force=True)
    session = _session()
    try:
        withdrawal = mark_withdrawal_outcome(session, withdrawal_id, data["status"])
        return jsonify({"id": withdrawal.id, "status": withdrawal.status.value})
    except RecoveryError as e:
        return jsonify({"error": str(e)}), 400



# Read endpoints


@api.get("/users/<user_external_id>/sales")
def list_sales(user_external_id):
    session = _session()
    user = session.query(User).filter_by(external_id=user_external_id).one()
    sales = session.query(Sale).filter_by(user_id=user.id).all()
    return jsonify([{
        "id": s.id, "status": s.status.value, "earning": str(s.earning),
        "advance_paid": s.advance_paid, "advance_amount": str(s.advance_amount),
    } for s in sales])


@api.get("/users/<user_external_id>/payouts")
def list_payouts(user_external_id):
    session = _session()
    user = session.query(User).filter_by(external_id=user_external_id).one()
    payouts = session.query(Payout).filter_by(user_id=user.id).all()
    return jsonify([{
        "id": p.id, "sale_id": p.sale_id, "type": p.type.value,
        "amount": str(p.amount), "status": p.status.value,
    } for p in payouts])
