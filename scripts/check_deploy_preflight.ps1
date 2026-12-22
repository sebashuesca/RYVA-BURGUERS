# Prueba el preflight de deploy/gcp/deploy.ps1 con -Execute y dobles de gcloud y docker.
# Uso (desde la raiz del repo): powershell -File scripts/check_deploy_preflight.ps1
# No toca GCP ni Docker: el PATH se reduce a una carpeta temporal con los dobles y System32, y
# aborta si gcloud o docker no resuelven dentro de esa carpeta.

$ErrorActionPreference = 'Stop'
$deploy = Join-Path (Split-Path -Parent $PSScriptRoot) 'deploy\gcp\deploy.ps1'
$stubs = Join-Path ([IO.Path]::GetTempPath()) ('ryva-preflight-' + [guid]::NewGuid().ToString('N'))
$callLog = Join-Path $stubs 'calls.log'
$oldPath = $env:PATH
$script:failures = 0

# Doble de gcloud: el estado de cada secreto sale de <secreto>.state (sin archivo = no existe).
$gcloudStub = @'
@echo off
echo gcloud %*>>"%~dp0calls.log"
if not "%1 %2 %3"=="secrets versions describe" exit /b 0
if not exist "%~dp0%6.state" exit /b 1
type "%~dp0%6.state"
exit /b 0
'@
$dockerStub = @'
@echo off
echo docker %*>>"%~dp0calls.log"
exit /b 0
'@

$secrets = 'ryva-jwt-secret-key', 'ryva-mysql-password', 'ryva-redis-password', 'ryva-internal-service-token',
    'ryva-telegram-bot-token', 'ryva-telegram-webhook-secret'
$good = @{
    ProjectId = 'p'; Tag = 't'; SqlPrivateIp = '10.0.0.2'; RedisHost = '10.0.0.3'; TelegramAdminChatId = '1'
    Domain = 'ejemplo.test'; AdminEmail = 'a@ejemplo.test'
}

function Test-Case {
    param([string]$Name, [hashtable]$Params = @{}, [hashtable]$States = @{}, [string[]]$Switches = @(),
        [string[]]$ErrorHas = @(), [string]$CallsHave = '', [string]$CallsLack = '', [switch]$NoCalls)
    Get-ChildItem $stubs -Filter '*.state' | Remove-Item
    foreach ($s in $secrets) {
        $state = if ($States.ContainsKey($s)) { $States[$s] } else { 'ENABLED' }
        if ($state) { Set-Content -Path (Join-Path $stubs "$s.state") -Value $state -Encoding Ascii }
    }
    Set-Content -Path $callLog -Value '' -Encoding Ascii
    $arguments = $good.Clone()
    foreach ($key in $Params.Keys) { $arguments[$key] = $Params[$key] }
    foreach ($switch in $Switches) { $arguments[$switch.TrimStart('-')] = $true }
    $message = ''
    try { & $deploy @arguments 6>$null | Out-Null } catch { $message = $_.Exception.Message }
    $calls = (Get-Content $callLog -Raw).Trim()

    $problems = @()
    if ($ErrorHas.Count -eq 0 -and $message) { $problems += "error inesperado: $message" }
    if ($ErrorHas.Count -gt 0 -and -not $message) { $problems += 'no fallo' }
    foreach ($text in $ErrorHas) { if (-not $message.Contains($text)) { $problems += "el error no menciona '$text': $message" } }
    if ($NoCalls -and $calls) { $problems += "ejecuto $(@($calls -split "`n").Count) comando(s)" }
    if ($CallsHave -and -not $calls.Contains($CallsHave)) { $problems += "no llego a '$CallsHave'" }
    if ($CallsLack -and $calls.Contains($CallsLack)) { $problems += "ejecuto '$CallsLack'" }
    if ($problems.Count -eq 0) { Write-Host "OK    $Name"; return }
    $script:failures++
    Write-Host "FALLO $Name - $($problems -join '; ')"
}

try {
    New-Item -ItemType Directory -Path $stubs | Out-Null
    Set-Content -Path (Join-Path $stubs 'gcloud.cmd') -Value $gcloudStub -Encoding Ascii
    Set-Content -Path (Join-Path $stubs 'docker.cmd') -Value $dockerStub -Encoding Ascii
    $env:PATH = "$stubs;$env:SystemRoot\System32"
    foreach ($tool in 'gcloud', 'docker') {
        $source = (Get-Command $tool).Source
        if (-not $source.StartsWith($stubs, [StringComparison]::OrdinalIgnoreCase)) { throw "$tool resuelve a $source, no al doble" }
    }

    $run = '-Execute', '-SkipLoadBalancer'
    foreach ($name in 'SqlPrivateIp', 'RedisHost', 'TelegramAdminChatId', 'AdminEmail', 'AdminName', 'Region',
        'Repository', 'Network', 'Subnet', 'ServiceAccountName') {
        Test-Case "-$name vacio" -Params @{ $name = '' } -Switches $run -ErrorHas "-$name" -NoCalls
    }
    Test-Case '-ProjectId y -Tag en blanco' -Params @{ ProjectId = '  '; Tag = ' ' } -Switches $run -ErrorHas '-ProjectId', '-Tag' -NoCalls
    Test-Case '-Domain vacio' -Params @{ Domain = '' } -Switches '-Execute' -ErrorHas '-Domain' -NoCalls
    Test-Case '-Domain vacio con -SkipLoadBalancer' -Params @{ Domain = '' } -Switches $run -CallsHave 'ryva-migrate'
    Test-Case 'valor de ejemplo' -Params @{ RedisHost = '<MEMORYSTORE_HOST>' } -Switches $run -ErrorHas '-RedisHost' -NoCalls
    Test-Case 'secretos DISABLED y DESTROYED' -Switches $run -CallsLack 'docker' `
        -States @{ 'ryva-jwt-secret-key' = 'DISABLED'; 'ryva-telegram-bot-token' = 'DESTROYED' } `
        -ErrorHas 'ryva-jwt-secret-key (DISABLED)', 'ryva-telegram-bot-token (DESTROYED)'
    Test-Case 'secreto inexistente' -Switches $run -CallsLack 'docker' `
        -States @{ 'ryva-redis-password' = '' } -ErrorHas 'ryva-redis-password (NO ENCONTRADO)'
    Test-Case 'todo correcto llega a construir y migrar' -Switches $run -CallsHave 'run jobs execute ryva-migrate'
    Test-Case 'sin -Execute no ejecuta nada' -Params @{ RedisHost = '' } -NoCalls
}
finally {
    $env:PATH = $oldPath
    if (Test-Path $stubs) { Remove-Item -Recurse -Force $stubs }
}

if ($script:failures -gt 0) { Write-Host "$($script:failures) caso(s) con fallo"; exit 1 }
Write-Host 'OK: preflight verificado con dobles (sin tocar GCP ni Docker)'
exit 0
