from decimal import Decimal, ROUND_HALF_UP

from app.models import Sale, SaleStatus, Payout, PayoutType, PayoutStatus, utcnow
from app.services.wallet_service import apply_ledger_entry

ADVANCE_RATE = Decimal("0.10")


def _round(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def run_advance_payout_job(session, user_id: int = None):
    """Scans PENDING sales not yet advanced and pays 10% advance on each.
    Returns a summary dict. Safe to call repeatedly / concurrently.
    """
    query = session.query(Sale).filter(
        Sale.status == SaleStatus.PENDING,
        Sale.advance_paid.is_(False),
    )
    if user_id is not None:
        query = query.filter(Sale.user_id == user_id)

    candidate_sales = query.all()

    paid_count = 0
    total_advanced = Decimal("0")

    for sale in candidate_sales:
        advance_amount = _round(Decimal(sale.earning) * ADVANCE_RATE)

        # Atomic, idempotent guard: only rows still advance_paid=False are
        # touched. If two workers race, only one UPDATE affects a row.
        result = session.query(Sale).filter(
            Sale.id == sale.id,
            Sale.advance_paid.is_(False),
        ).update({
            "advance_paid": True,
            "advance_amount": advance_amount,
            "advance_paid_at": utcnow(),
        }, synchronize_session=False)

        if result == 0:
            continue  # another run/worker already advanced this sale

        session.add(Payout(
            user_id=sale.user_id,
            sale_id=sale.id,
            type=PayoutType.ADVANCE,
            amount=advance_amount,
            status=PayoutStatus.COMPLETED,
        ))
        apply_ledger_entry(
            session, sale.user_id, advance_amount,
            reason="advance_payout",
            reference_type="sale", reference_id=sale.id,
        )
        paid_count += 1
        total_advanced += advance_amount

    session.commit()
    return {"sales_advanced": paid_count, "total_advanced": str(total_advanced)}
