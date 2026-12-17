"""Cuentas de desarrollo (ADMIN / CASHIER / KITCHEN) con contraseñas aleatorias y rotación obligatoria."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from _common.domain.session_policy import bump_token_version
from _common.models import Role, User
from _common.security.passwords import generate_initial_password, hash_password

from .credentials_output import IssuedCredential

DEV_ACCOUNTS = (
    ("ADMIN", "Admin Dev", "admin.dev@ryva-burgers.com"),
    ("CASHIER", "Caja Dev", "caja.dev@ryva-burgers.com"),
    ("KITCHEN", "Cocina Dev", "cocina.dev@ryva-burgers.com"),
)


def issue_dev_credentials(db: Session, *, reset: bool = False) -> list[IssuedCredential]:
    """
    Crea las cuentas que falten (y, con `reset`, regenera las existentes) con una contraseña
    aleatoria nueva y `must_change_password=True`. Devuelve solo las credenciales emitidas
    en esta corrida; una cuenta existente sin `reset` no se toca ni se devuelve.
    """
    issued: list[IssuedCredential] = []
    for role_name, display_name, correo in DEV_ACCOUNTS:
        role = db.scalar(select(Role).where(Role.nombre == role_name))
        if role is None:
            raise RuntimeError(f"Rol {role_name} no sembrado; ejecuta primero el seed de roles")
        user = db.scalar(select(User).where(User.correo == correo))
        if user is not None and not reset:
            continue
        password = generate_initial_password()
        if user is None:
            db.add(
                User(
                    role_id=role.id,
                    nombre=display_name,
                    correo=correo,
                    password_hash=hash_password(password),
                    activo=True,
                    must_change_password=True,
                )
            )
        else:
            user.password_hash = hash_password(password)
            user.must_change_password = True
            bump_token_version(user)  # las sesiones emitidas con la contraseña anterior dejan de valer
        issued.append(IssuedCredential(rol=role_name, correo=correo, password=password))
    db.commit()
    return issued
