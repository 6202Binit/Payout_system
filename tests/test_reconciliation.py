from decimal import Decimal
import pytest
from app.models import Sale, SaleStatus
from app.services.advance_payout_service import run_advance_payout_job
from app.services.reconciliation_service import reconcile_sale, InvalidReconciliationError
from app.services.wallet_service import get_or_create_wallet


def test_approved_case_from_pdf(session, john, brand1):
    sale = Sale(user_id=john.id, brand_id=brand1.id, earning=Decimal("30"),
                status=SaleStatus.PENDING)
    session.add(sale)
    session.commit()
    run_advance_payout_job(session)  # advance = 3

    result = reconcile_sale(session, sale.id, "approved")
    assert result["final_adjustment"] == "27.00"

    wallet = get_or_create_wallet(session, john.id)
    assert wallet.balance == Decimal("30.00")  # 3 advance + 27 final = 30


def test_rejected_case_from_pdf(session, john, brand1):
    sale = Sale(user_id=john.id, brand_id=brand1.id, earning=Decimal("50"),
                status=SaleStatus.PENDING)
    session.add(sale)
    session.commit()
    run_advance_payout_job(session)  # advance = 5

    result = reconcile_sale(session, sale.id, "rejected")
    assert result["final_adjustment"] == "-5.00"

    wallet = get_or_create_wallet(session, john.id)
    assert wallet.balance == Decimal("0.00")  # 5 advance - 5 clawback = 0


def test_cannot_reconcile_twice(session, john, brand1):
    sale = Sale(user_id=john.id, brand_id=brand1.id, earning=Decimal("50"),
                status=SaleStatus.PENDING)
    session.add(sale)
    session.commit()
    run_advance_payout_job(session)

    reconcile_sale(session, sale.id, "approved")
    with pytest.raises(InvalidReconciliationError):
        reconcile_sale(session, sale.id, "rejected")


def test_reconcile_without_prior_advance_still_works(session, john, brand1):
    """Sale reconciled before the advance job ever ran on it -- should still
    settle correctly (advance_paid defaults to 0)."""
    sale = Sale(user_id=john.id, brand_id=brand1.id, earning=Decimal("100"),
                status=SaleStatus.PENDING)
    session.add(sale)
    session.commit()

    result = reconcile_sale(session, sale.id, "approved")
    assert result["final_adjustment"] == "100.00"


def test_rejected_sale_can_drive_balance_negative(session, john, brand1):
    """If a user withdraws their advance and the sale is later rejected,
    the wallet can go negative -- representing money owed back. This is a
    deliberate design trade-off (see docs/LLD.md)."""
    sale = Sale(user_id=john.id, brand_id=brand1.id, earning=Decimal("50"),
                status=SaleStatus.PENDING)
    session.add(sale)
    session.commit()
    run_advance_payout_job(session)  # +5

    from app.services.withdrawal_service import request_withdrawal
    request_withdrawal(session, john.id, Decimal("5"))  # balance -> 0

    reconcile_sale(session, sale.id, "rejected")  # -5 clawback

    wallet = get_or_create_wallet(session, john.id)
    assert wallet.balance == Decimal("-5.00")
