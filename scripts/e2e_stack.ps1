# Stack aislado de las pruebas E2E: proyecto Compose ryva-e2e en http://127.0.0.1:8090.
# Uso (desde cualquier carpeta):
#   powershell -File scripts/e2e_stack.ps1 -Action up     # construye, levanta y migra
#   powershell -File scripts/e2e_stack.ps1 -Action web    # reconstruye solo el SPA
#   powershell -File scripts/e2e_stack.ps1 -Action down   # lo elimina con SUS volumenes y su .env.e2e
# No lee .env ni toca el stack de desarrollo. Los datos de seed los pone la propia suite (e2e/global-setup.ts).
param([Parameter(Mandatory)] [ValidateSet('up', 'web', 'down')] [string]$Action)

$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$envFile = Join-Path (Get-Location) '.env.e2e'

function Invoke-Compose {
    param([string[]]$Arguments)
    $all = @('compose', '-p', 'ryva-e2e', '--env-file', '.env.e2e', '-f', 'docker-compose.yml', '-f', 'docker-compose.e2e.yml') + $Arguments
    & docker @all
    if ($LASTEXITCODE -ne 0) { throw "Fallo ($LASTEXITCODE): docker compose $($Arguments -join ' ')" }
}

function New-Secret {
    $bytes = New-Object byte[] 24
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
}

# Parte de .env.example: secretos al azar y estos valores propios. Sin avisos reales a Telegram, y con
# revalidacion del stream cada 12 s para que la prueba de sesion revocada no espere un minuto (siempre
# por encima de DB_READ_TIMEOUT_SECONDS).
function New-EnvFile {
    $own = @{ NGINX_PORT = '8090'; NOTIFICATION_MODE = 'simulator'; KDS_STREAM_REVALIDATE_SECONDS = '12' }
    $lines = foreach ($line in [IO.File]::ReadAllLines((Join-Path (Get-Location) '.env.example'))) {
        if ($line -match '^(\w+)=') {
            $key = $Matches[1]
            if ($own.ContainsKey($key)) { "$key=$($own[$key])"; continue }
            if ($line -match '=change_me') { "$key=$(New-Secret)"; continue }
        }
        $line
    }
    [IO.File]::WriteAllLines($envFile, [string[]]$lines, (New-Object Text.UTF8Encoding $false))
}

if (-not (Test-Path $envFile)) { New-EnvFile }

switch ($Action) {
    'up' {
        Invoke-Compose @('up', '-d', '--build', '--wait', '--quiet-pull')
        Invoke-Compose @('exec', '-T', 'admin-api', 'alembic', 'upgrade', 'head')
        Write-Host 'OK: stack E2E en http://127.0.0.1:8090'
    }
    'web' { Invoke-Compose @('up', '-d', '--build', '--wait', '--no-deps', 'web') }
    'down' {
        Invoke-Compose @('down', '-v', '--remove-orphans')
        Remove-Item $envFile
    }
}
