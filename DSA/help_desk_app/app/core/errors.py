"""Domain errors raised by services. The API layer maps these to HTTP status codes."""


class DomainError(Exception):
    pass


class CustomerNotFound(DomainError):
    pass


class AgentNotFound(DomainError):
    pass


class TicketNotFound(DomainError):
    """Ticket missing, or not in a state that allows the requested action."""


class EmailAlreadyRegistered(DomainError):
    pass


class InvalidCredentials(DomainError):
    """Wrong email or password (deliberately one error, so callers can't tell which)."""


class InvalidToken(DomainError):
    """Missing, malformed, expired, revoked or wrong-type token."""


class Forbidden(DomainError):
    """Authenticated, but the role does not allow this action."""


class RateLimited(DomainError):
    def __init__(self, retry_after: int):
        super().__init__(f"retry after {retry_after}s")
        self.retry_after = retry_after
