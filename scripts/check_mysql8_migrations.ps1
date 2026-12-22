# Verifica que PyMySQL y las migraciones Alembic funcionan en MySQL 8.4 LTS (paridad con Cloud SQL).
# Uso (desde la raiz del repo): powershell -File scripts/check_mysql8_migrations.ps1
# Levanta un MySQL 8.4 efimero con el parche fijado en docker-compose.yml (perfil mysqlcheck), comprueba el
# login con caching_sha2_password (sin mysql_native_password) y corre upgrade -> downgrade -> upgrade -> check
# con la imagen admin-api y lo elimina siempre. No toca MariaDB ni los servicios de desarrollo.
# Las credenciales vienen de .env (via compose); la URL la arma _common/db.py desde
# MARIADB_HOST / MYSQL_DATABASE, asi no hay que codificar caracteres especiales de la clave.

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Invoke-Step {
    param([string]$Title, [string[]]$DockerArgs)
    Write-Host "== $Title"
    & docker @DockerArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Fallo el paso '$Title' (codigo $LASTEXITCODE)"
    }
}

$RunAdminApi = @(
    "compose", "--profile", "mysqlcheck", "run", "--rm", "--no-deps",
    "-e", "MARIADB_HOST=mysql8",
    "-e", "MARIADB_PORT=3306",
    "-e", "MYSQL_DATABASE=ryva_mysql8_check",
    "admin-api"
)

function Invoke-Alembic {
    param([string]$Title, [string[]]$AlembicArgs)
    Invoke-Step $Title ($RunAdminApi + @("alembic") + $AlembicArgs)
}

# Con el mismo engine que los servicios. Debe ser la PRIMERA conexion del usuario: despues el servidor
# cachea el hash y ya no hace falta el intercambio RSA (paquete cryptography) que se quiere probar.
$AuthProbe = @'
from sqlalchemy import text
from _common.db import create_db_engine
with create_db_engine().connect() as conn:
    version = conn.scalar(text('SELECT VERSION()'))
    account = conn.scalar(text('SHOW CREATE USER CURRENT_USER()'))
    native = conn.scalar(text('SELECT PLUGIN_STATUS FROM information_schema.PLUGINS WHERE PLUGIN_NAME = :n'), {'n': 'mysql_native_password'})
print('MySQL', version, '| mysql_native_password:', native)
assert version.startswith('8.4.'), version
assert 'caching_sha2_password' in account, 'la cuenta no usa caching_sha2_password'
assert native != 'ACTIVE', 'mysql_native_password esta activo'
print('login con caching_sha2_password OK')
'@

function Invoke-AuthCheck {
    param([string]$Title)
    Invoke-Step $Title ($RunAdminApi + @("python", "-c", $AuthProbe))
}

$exitCode = 0
try {
    Invoke-Step "mysql8 up (espera healthy)" @("compose", "--profile", "mysqlcheck", "up", "-d", "--wait", "mysql8")
    Invoke-AuthCheck "login PyMySQL"
    Invoke-Alembic "alembic upgrade head" @("upgrade", "head")
    Invoke-Alembic "alembic downgrade base" @("downgrade", "base")
    Invoke-Alembic "alembic upgrade head (2)" @("upgrade", "head")
    Invoke-Alembic "alembic check" @("check")
    Write-Host "OK: migraciones verificadas en MySQL 8"
}
catch {
    Write-Host "ERROR: $($_.Exception.Message)"
    $exitCode = 1
}
finally {
    Write-Host "== teardown mysql8"
    & docker compose --profile mysqlcheck rm -sf mysql8
}
exit $exitCode
