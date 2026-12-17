"""Traducción común de errores de dominio a respuestas HTTP para todos los microservicios."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from .domain.errors import (
    AccessDenied,
    AuthenticationError,
    AuthenticationRequired,
    ConflictError,
    DomainError,
    InvalidCommandError,
    InvalidTransitionError,
    NotFoundError,
    PasswordChangeRequired,
    PaymentStateConflict,
    TooManyAttempts,
    TransferP0Violation,
    WebOrderRequiresAdmin,
)

DOMAIN_ERROR_STATUS: dict[type[DomainError], int] = {
    NotFoundError: status.HTTP_404_NOT_FOUND,
    TransferP0Violation: status.HTTP_403_FORBIDDEN,
    WebOrderRequiresAdmin: status.HTTP_403_FORBIDDEN,
    InvalidTransitionError: status.HTTP_409_CONFLICT,
    PaymentStateConflict: status.HTTP_409_CONFLICT,
    InvalidCommandError: status.HTTP_422_UNPROCESSABLE_ENTITY,
    ConflictError: status.HTTP_409_CONFLICT,
    AuthenticationError: status.HTTP_401_UNAUTHORIZED,
    PasswordChangeRequired: status.HTTP_403_FORBIDDEN,
    AuthenticationRequired: status.HTTP_401_UNAUTHORIZED,
    AccessDenied: status.HTTP_403_FORBIDDEN,
    TooManyAttempts: status.HTTP_429_TOO_MANY_REQUESTS,
}


def status_for(exc: DomainError) -> int:
    for exc_type in type(exc).__mro__:
        if exc_type in DOMAIN_ERROR_STATUS:
            return DOMAIN_ERROR_STATUS[exc_type]
    return status.HTTP_400_BAD_REQUEST


def register_domain_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain_error_handler(_request: Request, exc: DomainError) -> JSONResponse:
        headers = {"Retry-After": str(exc.retry_after)} if isinstance(exc, TooManyAttempts) else None
        return JSONResponse(
            status_code=status_for(exc),
            content={"detail": exc.message, "code": exc.code},
            headers=headers,
        )
