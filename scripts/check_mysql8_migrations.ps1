# Verifica que las migraciones Alembic funcionan en MySQL 8 (paridad con Cloud SQL).
# Uso (desde la raiz del repo): powershell -File scripts/check_mysql8_migrations.ps1
# Levanta un MySQL 8.0 efimero con el parche fijado en docker-compose.yml (perfil mysqlcheck), corre upgrade -> downgrade -> upgrade -> check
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

function Invoke-Alembic {
    param([string]$Title, [string[]]$AlembicArgs)
    $dockerArgs = @(
        "compose", "--profile", "mysqlcheck", "run", "--rm", "--no-deps",
        "-e", "MARIADB_HOST=mysql8",
        "-e", "MARIADB_PORT=3306",
        "-e", "MYSQL_DATABASE=ryva_mysql8_check",
        "admin-api", "alembic"
    ) + $AlembicArgs
    Invoke-Step $Title $dockerArgs
}

$exitCode = 0
try {
    Invoke-Step "mysql8 up (espera healthy)" @("compose", "--profile", "mysqlcheck", "up", "-d", "--wait", "mysql8")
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
