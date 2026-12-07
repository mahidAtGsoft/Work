"""Domain errors raised by services. Routers will map these to HTTP status codes."""


class DomainError(Exception):
    pass


class CustomerNotFound(DomainError):
    pass


class AgentNotFound(DomainError):
    pass


class TicketNotFound(DomainError):
    """Ticket missing, or not in a state that allows the requested action."""
