"""Errores de dominio. La capa HTTP los traduce (ver `_common.http_errors`)."""


class DomainError(Exception):
    """Base de todos los errores de negocio. `code` es estable y apto para clientes."""

    code = "domain_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(DomainError):
    code = "not_found"


class TransferP0Violation(DomainError):
    """Regla P0: un pago TRANSFER no confirmado no puede llevar el pedido a cocina."""

    code = "transfer_requires_admin"


class WebOrderRequiresAdmin(DomainError):
    """Solo el ADMIN acepta pedidos web públicos; el CASHIER opera únicamente el POS."""

    code = "web_order_requires_admin"


class InvalidTransitionError(DomainError):
    code = "invalid_transition"


class PaymentStateConflict(DomainError):
    code = "payment_state_conflict"


class InvalidCommandError(DomainError):
    code = "invalid_command"


class AuthenticationError(DomainError):
    """Credenciales inválidas. El mensaje nunca distingue correo inexistente de contraseña errónea."""

    code = "invalid_credentials"


class PasswordChangeRequired(DomainError):
    """El usuario debe rotar su contraseña antes de cualquier operación."""

    code = "password_change_required"


class AuthenticationRequired(DomainError):
    """La operación exige un usuario autenticado."""

    code = "authentication_required"


class AccessDenied(DomainError):
    """El usuario autenticado no tiene el rol requerido."""

    code = "forbidden"


class TooManyAttempts(DomainError):
    """Demasiados intentos fallidos de autenticación; `retry_after` en segundos."""

    code = "too_many_attempts"

    def __init__(self, message: str, *, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ConflictError(DomainError):
    """Conflicto de unicidad o integridad referencial (duplicados, entidades en uso)."""

    code = "conflict"
