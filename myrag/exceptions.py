"""Typed exception hierarchy and user-safe error formatting for MyRAG backend layers."""

import re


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


def _detect_ai_service(raw: str) -> str:
    lowered = raw.lower()
    if "system one" in lowered:
        return "System One"
    if "embedding" in lowered:
        return "Embedding"
    if "vision" in lowered:
        return "Vision OCR"
    return "LLM"


def _strip_json_suffix(text: str) -> str:
    stripped = re.sub(r"\s*[:\-–]?\s*[\{\[].*$", "", text, flags=re.DOTALL).strip()
    return stripped or text


def format_user_error(exc: Exception) -> str:
    """Return a clean human-readable message for the UI without exposing raw JSON payloads."""
    raw = str(exc).strip()
    if isinstance(exc, RateLimitError):
        return "Dịch vụ AI đang tạm quá tải (HTTP 429). Vui lòng thử lại sau vài giây."
    if isinstance(exc, ConfigurationError):
        return (
            "Chưa cấu hình đầy đủ khóa API hoặc thiết lập mô hình AI. "
            "Vui lòng kiểm tra file .env và mục Cài đặt."
        )
    if isinstance(exc, NetworkError):
        return "Không thể kết nối tới dịch vụ AI. Vui lòng kiểm tra kết nối mạng và thử lại."
    if isinstance(exc, ExternalServiceError):
        service = _detect_ai_service(raw)
        code_match = re.search(r"\bHTTP\s+(\d{3})\b", raw)
        status_code = int(code_match.group(1)) if code_match else None
        if status_code in {401, 403}:
            return (
                f"Khóa API {service} không hợp lệ hoặc bị từ chối quyền truy cập "
                f"(HTTP {status_code}). Vui lòng kiểm tra lại API key."
            )
        if status_code in {400, 413, 422}:
            return (
                f"Yêu cầu gửi tới {service} không hợp lệ hoặc vượt giới hạn mô hình "
                f"(HTTP {status_code}). Vui lòng xem chi tiết kỹ thuật trên terminal backend."
            )
        if status_code is not None and status_code >= 500:
            return (
                f"Dịch vụ {service} đang gặp sự cố tạm thời (HTTP {status_code}). "
                "Vui lòng thử lại sau ít phút."
            )
        return (
            f"Không thể nhận phản hồi hợp lệ từ {service}. "
            "Vui lòng thử lại hoặc xem chi tiết trên terminal backend."
        )
    if isinstance(exc, MyRAGError):
        cleaned = _strip_json_suffix(raw)
        return cleaned or "Yêu cầu không hợp lệ."
    return "Đã xảy ra lỗi hệ thống khi xử lý yêu cầu. Vui lòng xem chi tiết trên terminal backend."
