
from datetime import datetime, timezone
from decimal import Decimal
import enum

from sqlalchemy import (
    Column, Integer, String, Numeric, DateTime, Boolean, ForeignKey, Enum,
    UniqueConstraint, Index
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def utcnow():
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class SaleStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class PayoutType(str, enum.Enum):
    ADVANCE = "advance"                # 10% advance on a pending sale
    FINAL_SETTLEMENT = "final"         # payout/adjustment after reconciliation


class PayoutStatus(str, enum.Enum):
    COMPLETED = "completed"           


class WithdrawalStatus(str, enum.Enum):
    INITIATED = "initiated"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class LedgerEntryType(str, enum.Enum):
    CREDIT = "credit"
    DEBIT = "debit"


# ---------------------------------------------------------------------------
# Core entities
# ---------------------------------------------------------------------------

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    external_id = Column(String(64), unique=True, nullable=False)  # e.g. "john_doe"
    name = Column(String(128), nullable=False)
    email = Column(String(128))
    created_at = Column(DateTime, default=utcnow)

    wallet = relationship("Wallet", back_populates="user", uselist=False)
    sales = relationship("Sale", back_populates="user")


class Brand(Base):
    __tablename__ = "brands"

    id = Column(Integer, primary_key=True)
    name = Column(String(64), unique=True, nullable=False)


class Sale(Base):
    __tablename__ = "sales"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    brand_id = Column(Integer, ForeignKey("brands.id"), nullable=False)

    earning = Column(Numeric(12, 2), nullable=False)
    status = Column(Enum(SaleStatus), nullable=False, default=SaleStatus.PENDING, index=True)

    # --- advance payout tracking ---
    advance_paid = Column(Boolean, nullable=False, default=False)
    advance_amount = Column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    advance_paid_at = Column(DateTime, nullable=True)

    # --- reconciliation tracking ---
    reconciled_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=utcnow)

    user = relationship("User", back_populates="sales")
    brand = relationship("Brand")
    payouts = relationship("Payout", back_populates="sale")

    __table_args__ = (
        Index("ix_sales_user_status", "user_id", "status"),
    )


class Wallet(Base):
    """One withdrawable-balance wallet per user. Cached balance backed by
    the WalletTransaction ledger."""
    __tablename__ = "wallets"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    balance = Column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="wallet")


class WalletTransaction(Base):
    """Append-only ledger. Every credit/debit to a wallet is recorded here,
    with a pointer to *why* (sale advance, reconciliation adjustment,
    withdrawal, withdrawal reversal). This gives a full audit trail and lets
    the cached Wallet.balance be recomputed/verified at any time."""
    __tablename__ = "wallet_transactions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    entry_type = Column(Enum(LedgerEntryType), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)   # always positive; entry_type gives sign
    balance_after = Column(Numeric(12, 2), nullable=False)
    reason = Column(String(64), nullable=False)        # e.g. "advance_payout", "reconciliation_approved"
    reference_type = Column(String(32))                 # "sale" | "withdrawal"
    reference_id = Column(Integer)
    created_at = Column(DateTime, default=utcnow)


class Payout(Base):
    """Immutable audit record of every advance/final-settlement money
    movement tied to a sale. This is separate from WalletTransaction:
    Payout is business-meaning ("what happened to this sale"),
    WalletTransaction is accounting-meaning ("how did the balance change")."""
    __tablename__ = "payouts"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    sale_id = Column(Integer, ForeignKey("sales.id"), nullable=False)
    type = Column(Enum(PayoutType), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)    # signed: negative = clawback
    status = Column(Enum(PayoutStatus), nullable=False, default=PayoutStatus.COMPLETED)
    created_at = Column(DateTime, default=utcnow)

    sale = relationship("Sale", back_populates="payouts")

    __table_args__ = (
        # A sale can have at most ONE advance payout and ONE final settlement.
        UniqueConstraint("sale_id", "type", name="uq_payout_sale_type"),
    )


class WithdrawalRequest(Base):
    __tablename__ = "withdrawal_requests"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    amount = Column(Numeric(12, 2), nullable=False)
    status = Column(Enum(WithdrawalStatus), nullable=False, default=WithdrawalStatus.INITIATED)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
    reversed = Column(Boolean, nullable=False, default=False)  # true once recovery credit issued
