
from decimal import Decimal

from app.models import Sale, SaleStatus, Payout, PayoutType, PayoutStatus
from app.services.wallet_service import apply_ledger_entry


class InvalidReconciliationError(Exception):
    pass


def reconcile_sale(session, sale_id: int, new_status: str):
    if new_status not in (SaleStatus.APPROVED.value, SaleStatus.REJECTED.value):
        raise InvalidReconciliationError(
            f"new_status must be 'approved' or 'rejected', got {new_status!r}"
        )

    sale = session.query(Sale).filter(Sale.id == sale_id).with_for_update(
        read=False
    ).one_or_none() if session.bind.dialect.name != "sqlite" else \
        session.query(Sale).filter(Sale.id == sale_id).one_or_none()

    if sale is None:
        raise InvalidReconciliationError(f"Sale {sale_id} not found")

    if sale.status != SaleStatus.PENDING:
        raise InvalidReconciliationError(
            f"Sale {sale_id} already reconciled (status={sale.status.value}); "
            f"cannot reconcile twice."
        )

    advance_paid = Decimal(sale.advance_amount or 0)
    earning = Decimal(sale.earning)

    if new_status == SaleStatus.APPROVED.value:
        final_amount = earning - advance_paid
        sale.status = SaleStatus.APPROVED
        reason = "reconciliation_approved"
    else:
        final_amount = -advance_paid
        sale.status = SaleStatus.REJECTED
        reason = "reconciliation_rejected"

    sale.reconciled_at = _now()

    session.add(Payout(
        user_id=sale.user_id,
        sale_id=sale.id,
        type=PayoutType.FINAL_SETTLEMENT,
        amount=final_amount,
        status=PayoutStatus.COMPLETED,
    ))
    wallet = apply_ledger_entry(
        session, sale.user_id, final_amount,
        reason=reason,
        reference_type="sale", reference_id=sale.id,
    )

    session.commit()
    return {
        "sale_id": sale.id,
        "new_status": sale.status.value,
        "advance_paid": str(advance_paid),
        "final_adjustment": str(final_amount),
        "wallet_balance": str(wallet.balance),
    }


def _now():
    from app.models import utcnow
    return utcnow()
