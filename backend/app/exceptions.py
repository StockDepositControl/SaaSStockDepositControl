class DomainException(Exception):
    """
    Base exception class for all domain-related errors.
    """

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class EntityNotFoundException(DomainException):
    """
    Exception thrown when a requested domain entity is not found.
    """

    pass


class BusinessRuleViolationException(DomainException):
    """
    Exception thrown when a business rule constraint is violated.
    """

    pass


class NoActiveWorkSessionError(BusinessRuleViolationException):
    """
    Exception thrown when an operation requires an active work session, but none exists.
    """

    pass


class AuthorizationException(DomainException):
    """
    Exception thrown when an authenticated user lacks permission or assigned roles.
    """

    pass


class ConflictException(DomainException):
    """
    Exception thrown when an operation violates a uniqueness or state conflict rule.
    """

    pass


class TooManyRequestsException(DomainException):
    """
    Exception thrown when an abuse-control or rate/capacity limit is reached.
    """

    pass


class ServiceUnavailableException(DomainException):
    """
    Exception thrown when required runtime configuration or dependency is unavailable.
    """

    pass


NoActiveWorkSessionException = NoActiveWorkSessionError
