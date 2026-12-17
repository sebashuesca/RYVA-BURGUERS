"""
Salida de credenciales de un solo uso.

Las contraseñas se escriben SOLO en el stream recibido (stdout de la terminal del operador):
nunca pasan por `logging`, nunca se guardan en archivos y en BD solo vive su hash Argon2id.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TextIO


@dataclass(frozen=True)
class IssuedCredential:
    rol: str
    correo: str
    password: str

    def __repr__(self) -> str:  # evita filtrar la contraseña en reprs accidentales
        return f"IssuedCredential(rol={self.rol!r}, correo={self.correo!r}, password='***')"


def print_credentials(credentials: Sequence[IssuedCredential], out: TextIO) -> None:
    if not credentials:
        print("Sin credenciales nuevas: las cuentas existentes conservan su contraseña.", file=out)
        return
    print("=" * 72, file=out)
    print("CREDENCIALES DE UN SOLO USO: guárdalas ahora, NO se volverán a mostrar.", file=out)
    print("Cada cuenta debe cambiar su contraseña en el primer inicio de sesión.", file=out)
    print("ROL\tCORREO\tCONTRASEÑA", file=out)
    for cred in credentials:
        print(f"{cred.rol}\t{cred.correo}\t{cred.password}", file=out)
    print("=" * 72, file=out)
