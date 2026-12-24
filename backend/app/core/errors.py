from __future__ import annotations


class DomainError(Exception):
    """Base error raised by AgentOS domain services."""


class ResourceNotFoundError(DomainError):
    """Raised when a resource does not exist or is outside the caller's scope."""


class ForbiddenRoleError(DomainError):
    """Raised when a workspace member lacks permission for the requested operation."""


class InvalidCredentialsError(DomainError):
    """Raised when authentication credentials are invalid or the account is inactive."""


class InvalidIdempotencyKeyError(DomainError):
    """Raised when an Idempotency-Key header is missing or malformed."""


class IdempotencyConflictError(DomainError):
    """Raised when an Idempotency-Key is reused with a different request payload."""


class InvalidStateTransitionError(DomainError):
    """Raised when a requested turn state transition violates the W2.1 state machine."""


class LeaseLostError(DomainError):
    """Raised when a worker loses ownership, epoch, or validity of a turn lease."""


class TurnAlreadyFinalizedError(DomainError):
    """Raised when an operation targets a turn that is already in a terminal state."""


class PayloadTooLargeError(DomainError):
    """Raised when an uploaded or generated artifact exceeds the configured size limit."""

    status_code = 413
    error_code = "ARTIFACT_TOO_LARGE"


class UnsupportedMediaTypeError(DomainError):
    """Raised when an artifact media type is not in the allowed allowlist."""

    status_code = 415
    error_code = "UNSUPPORTED_MEDIA_TYPE"


class ToolPolicyDeniedError(DomainError):
    """Raised when a tool invocation is denied by policy or workspace scope."""

    status_code = 403
    error_code = "TOOL_POLICY_DENIED"


class ToolSchemaValidationError(DomainError):
    """Raised when a tool invocation payload fails schema validation."""

    status_code = 422
    error_code = "TOOL_SCHEMA_INVALID"


class ArtifactIntegrityError(DomainError):
    """Raised when stored artifact bytes are missing or fail integrity verification."""

    status_code = 500
    error_code = "ARTIFACT_INTEGRITY_ERROR"
