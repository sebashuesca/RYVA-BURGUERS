"""
Alta del PRIMER administrador (válido también en production).

    python backend/scripts/bootstrap_admin.py --email duena@ejemplo.com --nombre "Dueña"

Genera una contraseña aleatoria de un solo uso, la muestra una vez por stdout y deja la
cuenta con `must_change_password=True`. Se niega si ya existe un ADMIN activo: a partir de
ahí las altas se hacen desde Admin API.
"""

import argparse
from pathlib import Path
import sys
from typing import TextIO

_HERE = Path(__file__).resolve()
_REPO_ROOT = _HERE.parents[2]
for _candidate in (str(_REPO_ROOT), str(_REPO_ROOT / "services")):
    if Path(_candidate).exists() and _candidate not in sys.path:
        sys.path.insert(0, _candidate)

from sqlalchemy import select  # noqa: E402

from _common.db import script_session_factory  # noqa: E402
from _common.models import Role, User  # noqa: E402
from _common.security.passwords import generate_initial_password, hash_password  # noqa: E402

from backend.scripts.credentials_output import IssuedCredential, print_credentials  # noqa: E402

EXIT_OK, EXIT_REFUSED, EXIT_INVALID = 0, 1, 2


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Crea el primer ADMIN con contraseña de un solo uso.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--nombre", required=True)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, session_factory=None, out: TextIO | None = None) -> int:
    args = _parse_args(argv)
    out = out or sys.stdout
    correo = args.email.strip().lower()
    nombre = args.nombre.strip()
    if "@" not in correo or len(nombre) < 2:
        print("Abortado: correo o nombre inválidos.", file=out)
        return EXIT_INVALID

    with (session_factory or script_session_factory())() as db:
        role = db.scalar(select(Role).where(Role.nombre == "ADMIN"))
        if role is None:
            role = Role(nombre="ADMIN")
            db.add(role)
            db.flush()
        active_admin = db.scalar(select(User.id).where(User.role_id == role.id, User.activo.is_(True)).limit(1))
        if active_admin is not None:
            print("Abortado: ya existe un ADMIN activo; crea más usuarios desde Admin API.", file=out)
            return EXIT_REFUSED
        if db.scalar(select(User.id).where(User.correo == correo)) is not None:
            print("Abortado: el correo ya está registrado.", file=out)
            return EXIT_REFUSED

        password = generate_initial_password()
        db.add(
            User(
                role_id=role.id,
                nombre=nombre,
                correo=correo,
                password_hash=hash_password(password),
                activo=True,
                must_change_password=True,
            )
        )
        db.commit()

    print_credentials([IssuedCredential(rol="ADMIN", correo=correo, password=password)], out)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
