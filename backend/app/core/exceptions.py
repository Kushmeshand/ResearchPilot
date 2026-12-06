"""Custom exceptions and FastAPI exception handlers."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    """Base structured error for the ResearchPilot backend."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "APP_ERROR",
        status_code: int = 400,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details


class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(message, code="NOT_FOUND", status_code=404, details=details)


class BadRequestError(AppError):
    """Raised when a request fails domain validation."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(message, code="BAD_REQUEST", status_code=400, details=details)


class DatabaseError(AppError):
    """Raised when a database operation fails."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(message, code="DATABASE_ERROR", status_code=500, details=details)


class ConfigurationError(AppError):
    """Raised when required backend configuration such as an API key is missing or invalid."""

    def __init__(
        self,
        message: str,
        details: Any = None,
        *,
        code: str = "CONFIGURATION_ERROR",
        status_code: int = 503,
    ) -> None:
        super().__init__(message, code=code, status_code=status_code, details=details)


class LLMQuotaError(AppError):
    """Raised when the Gemini API rejects a request due to rate or quota limits."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(message, code="LLM_QUOTA_EXCEEDED", status_code=429, details=details)


class LLMTimeoutError(AppError):
    """Raised when a Gemini API request times out."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(message, code="LLM_TIMEOUT", status_code=504, details=details)


class LLMServiceError(AppError):
    """Raised when the Gemini API returns an error or invalid response."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(message, code="LLM_SERVICE_ERROR", status_code=502, details=details)


def _error_payload(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Attach unified JSON error handlers to the FastAPI instance."""

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_error_payload(
                "VALIDATION_ERROR",
                "Request validation failed.",
                jsonable_encoder(exc.errors()),
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload("HTTP_ERROR", str(exc.detail)),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content=_error_payload("INTERNAL_ERROR", "An unexpected internal error occurred."),
        )
