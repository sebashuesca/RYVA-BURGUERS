"""
Día 6, Tarea 3: credenciales de arranque.

`seed_demo --dev-users` y `bootstrap_admin` imprimen UNA vez por stdout contraseñas aleatorias
(nunca en logging, archivos ni BD en claro), obligan a rotarlas y respetan ENVIRONMENT=production.
"""

import io
import logging

import pytest
from sqlalchemy import select

from _common.models import Role, User
from backend.scripts import bootstrap_admin, seed_demo

DEV_EMAILS = {"admin.dev@ryva-burgers.com", "caja.dev@ryva-burgers.com", "cocina.dev@ryva-burgers.com"}


def _credentials(output: str) -> dict[str, tuple[str, str]]:
    """Líneas `ROL<TAB>correo<TAB>contraseña` -> {correo: (rol, contraseña)}."""
    found = {}
    for line in output.splitlines():
        parts = line.strip().split("\t")
        if len(parts) == 3 and "@" in parts[1]:
            found[parts[1]] = (parts[0], parts[2])
    return found


def _run(module, argv, new_session):
    out = io.StringIO()
    code = module.main(argv, session_factory=new_session, out=out)
    return code, out.getvalue()


def _login(apps, correo, password):
    return apps["identity"].post("/login", json={"correo": correo, "password": password})


@pytest.fixture(autouse=True)
def _clean_db_and_capture_all_logs(db_session, caplog):
    """`db_session` vacía la BD de pruebas; todos los logs quedan capturados para buscar fugas."""
    caplog.set_level(logging.DEBUG)


def test_dev_users_print_usable_credentials_once(apps, new_session, caplog, db_session):
    code, output = _run(seed_demo, ["--dev-users"], new_session)

    assert code == 0
    creds = _credentials(output)
    assert set(creds) == DEV_EMAILS
    assert {rol for rol, _ in creds.values()} == {"ADMIN", "CASHIER", "KITCHEN"}
    for correo, (_, password) in creds.items():
        assert len(password) >= 20
        resp = _login(apps, correo, password)
        assert resp.status_code == 200 and resp.json()["must_change_password"] is True
        assert password not in caplog.text
    with new_session() as session:
        stored = session.scalars(select(User.password_hash).where(User.correo.in_(DEV_EMAILS))).all()
    assert all(h.startswith("$argon2id$") for h in stored)
    assert not any(p in h for h in stored for _, p in creds.values())

    code, second = _run(seed_demo, ["--dev-users"], new_session)

    assert code == 0 and _credentials(second) == {}
    assert not any(p in second for _, p in creds.values())


def test_reset_dev_passwords_issues_new_ones_and_invalidates_old(apps, new_session, caplog):
    _, first = _run(seed_demo, ["--dev-users"], new_session)
    old = _credentials(first)
    with new_session() as session:  # simula que las cuentas ya rotaron su contraseña
        for user in session.scalars(select(User).where(User.correo.in_(DEV_EMAILS))):
            user.must_change_password = False
        session.commit()

    code, output = _run(seed_demo, ["--reset-dev-passwords"], new_session)

    assert code == 0
    new = _credentials(output)
    assert set(new) == DEV_EMAILS
    for correo in DEV_EMAILS:
        assert new[correo][1] != old[correo][1]
        assert _login(apps, correo, old[correo][1]).status_code == 401
        fresh = _login(apps, correo, new[correo][1])
        assert fresh.status_code == 200 and fresh.json()["must_change_password"] is True
        assert new[correo][1] not in caplog.text


def test_reset_dev_passwords_revokes_existing_sessions(apps, new_session):
    _, first = _run(seed_demo, ["--dev-users"], new_session)
    tokens = {correo: _login(apps, correo, pwd).json()["access_token"] for correo, (_, pwd) in _credentials(first).items()}
    for token in tokens.values():
        assert apps["identity"].get("/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200

    code, _ = _run(seed_demo, ["--reset-dev-passwords"], new_session)

    assert code == 0
    for correo, token in tokens.items():
        assert apps["identity"].get("/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401, correo


def test_seed_without_dev_users_prints_no_credentials(new_session):
    code, output = _run(seed_demo, [], new_session)

    assert code == 0 and _credentials(output) == {}


@pytest.mark.parametrize("argv", [[], ["--dev-users"], ["--reset-dev-passwords"]])
def test_seed_aborts_in_production(monkeypatch, new_session, argv):
    monkeypatch.setenv("ENVIRONMENT", "production")

    with pytest.raises(RuntimeError, match="ENVIRONMENT=production"):
        _run(seed_demo, argv, new_session)

    with new_session() as session:
        assert session.scalar(select(User).where(User.correo.in_(DEV_EMAILS))) is None


def test_bootstrap_admin_prints_one_time_password_and_forces_rotation(apps, new_session, caplog, seeded):
    code, output = _run(bootstrap_admin, ["--email", "Duena@RYVA-burgers.com", "--nombre", "Dueña RYVA"], new_session)

    assert code == 0
    ((correo, (rol, password)),) = _credentials(output).items()
    assert (correo, rol) == ("duena@ryva-burgers.com", "ADMIN")
    assert password not in caplog.text
    resp = _login(apps, correo, password)
    assert resp.status_code == 200 and resp.json()["must_change_password"] is True


def test_bootstrap_admin_refuses_when_an_active_admin_exists(new_session, seeded):
    _run(bootstrap_admin, ["--email", "primero@ryva-burgers.com", "--nombre", "Primero"], new_session)

    code, output = _run(bootstrap_admin, ["--email", "segundo@ryva-burgers.com", "--nombre", "Segundo"], new_session)

    assert code == 1 and _credentials(output) == {}
    assert "ya existe un ADMIN activo" in output
    with new_session() as session:
        assert session.scalar(select(User).where(User.correo == "segundo@ryva-burgers.com")) is None


def test_bootstrap_admin_creates_admin_role_if_missing(new_session, db_session):
    assert db_session.scalar(select(Role).where(Role.nombre == "ADMIN")) is None

    code, output = _run(bootstrap_admin, ["--email", "root@ryva-burgers.com", "--nombre", "Root"], new_session)

    assert code == 0 and "root@ryva-burgers.com" in _credentials(output)


def test_bootstrap_admin_works_in_production(monkeypatch, new_session, seeded):
    monkeypatch.setenv("ENVIRONMENT", "production")

    code, output = _run(bootstrap_admin, ["--email", "prod@ryva-burgers.com", "--nombre", "Prod"], new_session)

    assert code == 0 and "prod@ryva-burgers.com" in _credentials(output)
