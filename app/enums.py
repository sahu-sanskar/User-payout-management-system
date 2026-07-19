import enum


class SaleStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class AdvancePayoutStatus(str, enum.Enum):
    pending = "pending"
    transferred = "transferred"
    failed = "failed"


class LedgerEntryType(str, enum.Enum):
    approval_settlement = "approval_settlement"   # + (earning - advance)
    rejection_clawback = "rejection_clawback"     # - advance
    withdrawal = "withdrawal"                      # - amount withdrawn
    withdrawal_reversal = "withdrawal_reversal"    # + failed payout returned (Q2)


class WithdrawalStatus(str, enum.Enum):
    requested = "requested"
    processing = "processing"
    success = "success"
    failed = "failed"
    cancelled = "cancelled"
    rejected = "rejected"


# Terminal outcomes of a payout that mean money never reached the user (Q2 → reverse).
FAILED_WITHDRAWAL_STATES = {
    WithdrawalStatus.failed,
    WithdrawalStatus.cancelled,
    WithdrawalStatus.rejected,
}
