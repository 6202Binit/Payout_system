from decimal import Decimal
import pytest
from app.models import Sale, SaleStatus
from app.services.advance_payout_service import run_advance_payout_job
from app.services.withdrawal_service import request_withdrawal, WithdrawalError
from app.services.wallet_service import get_or_create_wallet


def _fund_wallet(session, user, brand, amount=Decimal("100")):
    sale = Sale(user_id=user.id, brand_id=brand.id, earning=amount, status=SaleStatus.PENDING)
    session.add(sale)
    session.commit()
    run_advance_payout_job(session)  # credits 10% = amount/10
    return sale


def test_withdrawal_succeeds_within_balance(session, john, brand1):
    _fund_wallet(session, john, brand1, Decimal("100"))  # wallet = 10
    withdrawal = request_withdrawal(session, john.id, Decimal("5"))
    assert withdrawal.status.value == "initiated"

    wallet = get_or_create_wallet(session, john.id)
    assert wallet.balance == Decimal("5.00")


def test_second_withdrawal_within_24h_is_blocked(session, john, brand1):
    _fund_wallet(session, john, brand1, Decimal("100"))
    request_withdrawal(session, john.id, Decimal("2"))
    with pytest.raises(WithdrawalError, match="24 hours"):
        request_withdrawal(session, john.id, Decimal("2"))


def test_withdrawal_exceeding_balance_rejected(session, john, brand1):
    _fund_wallet(session, john, brand1, Decimal("100"))  # wallet = 10
    with pytest.raises(WithdrawalError, match="Insufficient"):
        request_withdrawal(session, john.id, Decimal("999"))
