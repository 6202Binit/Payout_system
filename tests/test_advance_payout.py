from decimal import Decimal
from app.models import Sale, SaleStatus, Payout, PayoutType
from app.services.advance_payout_service import run_advance_payout_job
from app.services.wallet_service import get_or_create_wallet


def test_advance_payout_pays_10_percent(session, john, brand1):
    sale = Sale(user_id=john.id, brand_id=brand1.id, earning=Decimal("40"),
                status=SaleStatus.PENDING)
    session.add(sale)
    session.commit()

    result = run_advance_payout_job(session)
    assert result["sales_advanced"] == 1
    assert result["total_advanced"] == "4.00"

    session.refresh(sale)
    assert sale.advance_paid is True
    assert sale.advance_amount == Decimal("4.00")

    wallet = get_or_create_wallet(session, john.id)
    assert wallet.balance == Decimal("4.00")


def test_advance_payout_is_idempotent_on_rerun(session, john, brand1):
    sale = Sale(user_id=john.id, brand_id=brand1.id, earning=Decimal("40"),
                status=SaleStatus.PENDING)
    session.add(sale)
    session.commit()

    run_advance_payout_job(session)
    run_advance_payout_job(session)   # run again -- must NOT double pay
    run_advance_payout_job(session)   # and again

    wallet = get_or_create_wallet(session, john.id)
    assert wallet.balance == Decimal("4.00")

    payouts = session.query(Payout).filter_by(sale_id=sale.id, type=PayoutType.ADVANCE).all()
    assert len(payouts) == 1


def test_example_scenario_from_assignment(session, john, brand1):
    """Reproduces the exact worked example in the PDF:
    3 pending sales of Rs 40 each -> Rs 12 total advance.
    Then reconcile: 1 rejected, 2 approved.

    The PDF's "Final Payout = Rs 68" is the SUM OF THE RECONCILIATION-STEP
    ADJUSTMENTS ONLY (-4 clawback + 36 + 36), i.e. what gets settled at
    reconciliation time -- it does NOT include the Rs 12 advance that was
    already transferred earlier. The user's true lifetime total is
    advance + final adjustments = 12 + 68 = Rs 80, which sanity-checks
    correctly: Rs 0 from the rejected sale, Rs 40 + Rs 40 from the two
    approved ones.
    """
    sales = [Sale(user_id=john.id, brand_id=brand1.id, earning=Decimal("40"),
                  status=SaleStatus.PENDING) for _ in range(3)]
    session.add_all(sales)
    session.commit()

    result = run_advance_payout_job(session)
    assert result["total_advanced"] == "12.00"

    from app.services.reconciliation_service import reconcile_sale
    r1 = reconcile_sale(session, sales[0].id, "rejected")
    r2 = reconcile_sale(session, sales[1].id, "approved")
    r3 = reconcile_sale(session, sales[2].id, "approved")

    final_adjustments_sum = (
        Decimal(r1["final_adjustment"]) + Decimal(r2["final_adjustment"])
        + Decimal(r3["final_adjustment"])
    )
    assert final_adjustments_sum == Decimal("68.00")  # matches PDF exactly

    wallet = get_or_create_wallet(session, john.id)
    assert wallet.balance == Decimal("80.00")  # advance(12) + final(68)
