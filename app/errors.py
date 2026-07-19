class DomainError(Exception):
    """Base for business-rule violations, mapped to HTTP status codes in main.py."""

    status_code = 400
    code = "domain_error"

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class NotFoundError(DomainError):
    status_code = 404
    code = "not_found"


class ConflictError(DomainError):
    status_code = 409
    code = "conflict"


class InsufficientBalanceError(DomainError):
    status_code = 400
    code = "insufficient_balance"


class RateLimitedError(DomainError):
    status_code = 429
    code = "withdrawal_rate_limited"
