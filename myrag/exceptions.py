"""Typed exception hierarchy for MyRAG backend layers."""


class MyRAGError(Exception):
    """Base error with explicit HTTP status mapping and machine error code."""

    status_code: int = 500
    error_code: str = "myrag_error"

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
    ) -> None:
        super().__init__(message)
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code


class NotFoundError(MyRAGError):
    status_code = 404
    error_code = "not_found"


class InvalidInputError(MyRAGError):
    status_code = 400
    error_code = "invalid_input"


class ConfigurationError(MyRAGError):
    status_code = 500
    error_code = "configuration_error"


class AuthenticationError(MyRAGError):
    status_code = 401
    error_code = "authentication_error"


class ExternalServiceError(MyRAGError):
    status_code = 502
    error_code = "external_service_error"


class RateLimitError(MyRAGError):
    status_code = 429
    error_code = "rate_limit_error"


class DatabaseOperationError(MyRAGError):
    status_code = 500
    error_code = "database_operation_error"


class NetworkError(MyRAGError):
    status_code = 503
    error_code = "network_error"


class FileOperationError(MyRAGError):
    status_code = 500
    error_code = "file_operation_error"
