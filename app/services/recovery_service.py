
from app.models import WithdrawalRequest, WithdrawalStatus
from app.services.wallet_service import apply_ledger_entry

TERMINAL_FAILURE_STATUSES = {
    WithdrawalStatus.FAILED.value,
    WithdrawalStatus.CANCELLED.value,
    WithdrawalStatus.REJECTED.value,
}


class RecoveryError(Exception):
    pass


def mark_withdrawal_outcome(session, withdrawal_id: int, new_status: str):
    if new_status not in TERMINAL_FAILURE_STATUSES and new_status != WithdrawalStatus.COMPLETED.value:
        raise RecoveryError(f"Unsupported status transition: {new_status!r}")

    withdrawal = session.query(WithdrawalRequest).filter(
        WithdrawalRequest.id == withdrawal_id
    ).one_or_none()
    if withdrawal is None:
        raise RecoveryError(f"Withdrawal {withdrawal_id} not found")

    if withdrawal.status != WithdrawalStatus.INITIATED:
        raise RecoveryError(
            f"Withdrawal {withdrawal_id} is already in a terminal state "
            f"({withdrawal.status.value})"
        )

    withdrawal.status = WithdrawalStatus(new_status)

    if new_status in TERMINAL_FAILURE_STATUSES and not withdrawal.reversed:
        apply_ledger_entry(
            session, withdrawal.user_id, withdrawal.amount,
            reason=f"withdrawal_{new_status}_reversal",
            reference_type="withdrawal", reference_id=withdrawal.id,
        )
        withdrawal.reversed = True

    session.commit()
    return withdrawal
