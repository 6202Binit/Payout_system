from decimal import Decimal
from app.models import Wallet, WalletTransaction, LedgerEntryType, utcnow


def get_or_create_wallet(session, user_id):
    wallet = session.query(Wallet).filter_by(user_id=user_id).with_for_update(
        read=False
    ).one_or_none() if session.bind.dialect.name != "sqlite" else \
        session.query(Wallet).filter_by(user_id=user_id).one_or_none()

    if wallet is None:
        wallet = Wallet(user_id=user_id, balance=Decimal("0"))
        session.add(wallet)
        session.flush()
    return wallet


def apply_ledger_entry(session, user_id, signed_amount: Decimal, reason: str,
                        reference_type: str = None, reference_id: int = None):
    """Applies a signed amount (positive=credit, negative=debit) to the
    user's wallet and writes an immutable ledger row. Balance is allowed to
    go negative (represents a debt the user owes back, e.g. a rejected sale
    whose advance exceeds the user's remaining balance) -- see docs/LLD.md
    'Negative balances' trade-off note.
    """
    wallet = get_or_create_wallet(session, user_id)
    wallet.balance = (wallet.balance or Decimal("0")) + signed_amount
    wallet.updated_at = utcnow()

    entry_type = LedgerEntryType.CREDIT if signed_amount >= 0 else LedgerEntryType.DEBIT
    txn = WalletTransaction(
        user_id=user_id,
        entry_type=entry_type,
        amount=abs(signed_amount),
        balance_after=wallet.balance,
        reason=reason,
        reference_type=reference_type,
        reference_id=reference_id,
    )
    session.add(txn)
    return wallet
