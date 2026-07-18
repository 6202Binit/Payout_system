from decimal import Decimal
import pytest
from app.models import Sale, SaleStatus
from app.services.advance_payout_service import run_advance_payout_job
from app.services.withdrawal_service import request_withdrawal
from app.services.recovery_service import mark_withdrawal_outcome, RecoveryError
from app.services.wallet_service import get_or_create_wallet


def _fund_wallet(session, user, brand, amount=Decimal("100")):
    sale = Sale(user_id=user.id, brand_id=brand.id, earning=amount, status=SaleStatus.PENDING)
    session.add(sale)
    session.commit()
    run_advance_payout_job(session)


def test_failed_withdrawal_credits_balance_back(session, john, brand1):
    _fund_wallet(session, john, brand1, Decimal("100"))  # wallet = 10
    withdrawal = request_withdrawal(session, john.id, Decimal("10"))  # wallet = 0

    mark_withdrawal_outcome(session, withdrawal.id, "failed")

    wallet = get_or_create_wallet(session, john.id)
    assert wallet.balance == Decimal("10.00")  # credited back


def test_recovered_amount_can_be_withdrawn_again_immediately(session, john, brand1):
    """This is the crux of Question 2: after a failure/reversal, the user
    must be able to initiate another withdrawal for that amount -- even
    though a withdrawal already 'happened' in the same 24h window."""
    _fund_wallet(session, john, brand1, Decimal("100"))
    withdrawal = request_withdrawal(session, john.id, Decimal("10"))
    mark_withdrawal_outcome(session, withdrawal.id, "failed")

    retry = request_withdrawal(session, john.id, Decimal("10"))
    assert retry.status.value == "initiated"


def test_cannot_reverse_same_withdrawal_twice(session, john, brand1):
    _fund_wallet(session, john, brand1, Decimal("100"))
    withdrawal = request_withdrawal(session, john.id, Decimal("10"))
    mark_withdrawal_outcome(session, withdrawal.id, "failed")

    with pytest.raises(RecoveryError):
        mark_withdrawal_outcome(session, withdrawal.id, "failed")


def test_completed_withdrawal_not_reversed(session, john, brand1):
    _fund_wallet(session, john, brand1, Decimal("100"))
    withdrawal = request_withdrawal(session, john.id, Decimal("10"))
    mark_withdrawal_outcome(session, withdrawal.id, "completed")

    wallet = get_or_create_wallet(session, john.id)
    assert wallet.balance == Decimal("0.00")  # no reversal credit issued
