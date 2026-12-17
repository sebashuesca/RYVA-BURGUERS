"""Caso de uso: rotación de contraseña (obligatoria en el primer inicio de sesión)."""

import uuid

from sqlalchemy.orm import Session

from _common.domain.errors import AuthenticationError
from _common.domain.password_policy import validate_new_password
from _common.domain.session_policy import bump_token_version
from _common.repositories.user_repository import get_active_user_for_update
from _common.security.passwords import hash_password, verify_password

from ..schemas.auth import TokenOut
from .auth_service import issue_token

WRONG_CURRENT_PASSWORD = "Contraseña actual incorrecta"


def change_password(db: Session, user_id: uuid.UUID, current_password: str, new_password: str) -> TokenOut:
    """
    Verifica la contraseña actual, aplica la política y, en UNA transacción con la fila
    bloqueada, guarda el nuevo hash y apaga `must_change_password`. Ante cualquier fallo
    no persiste nada.
    """
    try:
        user = get_active_user_for_update(db, user_id)
        if user is None or not verify_password(current_password, user.password_hash):
            raise AuthenticationError(WRONG_CURRENT_PASSWORD)
        validate_new_password(new_password, current_password=current_password, correo=user.correo)
        user.password_hash = hash_password(new_password)
        user.must_change_password = False
        bump_token_version(user)
        db.commit()
    except Exception:
        db.rollback()
        raise
    # Se emite DESPUÉS del commit para que el token nuevo lleve la versión ya incrementada.
    return issue_token(user)
