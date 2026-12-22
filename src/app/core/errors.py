"""Domain errors mapped to HTTP status codes by the API layer."""


class DomainError(Exception):
    status_code = 400


class SlotTakenError(DomainError):
    status_code = 409


class NotFoundError(DomainError):
    status_code = 404


class InvalidSlotError(DomainError):
    status_code = 422


class DuplicateKeyError(DomainError):
    status_code = 409
