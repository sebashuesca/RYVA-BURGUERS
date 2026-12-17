"""Política de contraseñas para la rotación (función pura)."""

from .errors import InvalidCommandError

MIN_LENGTH = 12
MAX_LENGTH = 128


def validate_new_password(new_password: str, *, current_password: str | None, correo: str) -> None:
    """Lanza InvalidCommandError si la nueva contraseña no cumple la política.

    `current_password=None` indica que no hay contraseña previa (alta de usuario).
    """
    if len(new_password) < MIN_LENGTH:
        raise InvalidCommandError(f"La nueva contraseña debe tener al menos {MIN_LENGTH} caracteres")
    if len(new_password) > MAX_LENGTH:
        raise InvalidCommandError(f"La nueva contraseña debe tener como máximo {MAX_LENGTH} caracteres")
    if current_password is not None and new_password == current_password:
        raise InvalidCommandError("La nueva contraseña debe ser distinta de la actual")
    email_user = correo.split("@", 1)[0].strip().lower()
    if email_user and email_user in new_password.lower():
        raise InvalidCommandError("La nueva contraseña no puede contener el usuario del correo")
