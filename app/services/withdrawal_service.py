from datetime import timedelta
from decimal import Decimal

from app.models import WithdrawalRequest, WithdrawalStatus, utcnow
from app.services.wallet_service import get_or_create_wallet, apply_ledger_entry

COOLDOWN = timedelta(hours=24)


COOLDOWN_STATUSES = (WithdrawalStatus.INITIATED, WithdrawalStatus.COMPLETED)


class WithdrawalError(Exception):
    pass


def request_withdrawal(session, user_id: int, amount: Decimal):
    amount = Decimal(amount)
    if amount <= 0:
        raise WithdrawalError("Withdrawal amount must be positive")

    wallet = get_or_create_wallet(session, user_id)
    if wallet.balance < amount:
        raise WithdrawalError(
            f"Insufficient withdrawable balance: have {wallet.balance}, "
            f"requested {amount}"
        )

    cutoff = utcnow() - COOLDOWN
    # NOTE: SQLite stores naive datetimes; comparisons below assume a single
    # consistent timezone convention across the app (UTC, naive-in-DB).
    recent = session.query(WithdrawalRequest).filter(
        WithdrawalRequest.user_id == user_id,
        WithdrawalRequest.status.in_(COOLDOWN_STATUSES),
        WithdrawalRequest.created_at >= cutoff.replace(tzinfo=None),
    ).order_by(WithdrawalRequest.created_at.desc()).first()

    if recent is not None:
        next_allowed = recent.created_at + COOLDOWN
        raise WithdrawalError(
            f"Only one withdrawal allowed every 24 hours. "
            f"Next withdrawal allowed at {next_allowed.isoformat()}"
        )

    withdrawal = WithdrawalRequest(
        user_id=user_id, amount=amount, status=WithdrawalStatus.INITIATED
    )
    session.add(withdrawal)
    session.flush()

    apply_ledger_entry(
        session, user_id, -amount,
        reason="withdrawal_initiated",
        reference_type="withdrawal", reference_id=withdrawal.id,
    )

    session.commit()
    return withdrawal
