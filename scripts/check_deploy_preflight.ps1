# Prueba deploy/gcp/deploy.ps1 con -Execute y dobles de gcloud y docker: preflight y archivo de variables.
# Uso (desde la raiz del repo): powershell -File scripts/check_deploy_preflight.ps1
# No toca GCP ni Docker: el PATH se reduce a una carpeta temporal con los dobles y System32, y
# aborta si gcloud o docker no resuelven dentro de esa carpeta.

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$deploy = Join-Path $root 'deploy\gcp\deploy.ps1'
$references = Join-Path $root 'tests\support\deploy_env'
$stubs = Join-Path ([IO.Path]::GetTempPath()) ('ryva-preflight-' + [guid]::NewGuid().ToString('N'))
$ps1Stubs = Join-Path $stubs 'ps1'
$envTemp = Join-Path $stubs 'con espacio'   # TEMP durante la prueba: aqui escribe deploy.ps1 sus YAML
$callLog = Join-Path $stubs 'calls.log'
$oldPath, $oldTemp, $oldTmp = $env:PATH, $env:TEMP, $env:TMP
$script:failures = 0

# Doble de gcloud: el estado de cada secreto sale de <secreto>.state (sin archivo = no existe). En
# `run deploy X` y `run jobs deploy X` copia el archivo de --env-vars-file a X.yaml y falla si existe fail-X.
$gcloudStub = @'
@echo off
setlocal
echo gcloud %*>>"%~dp0calls.log"
if "%1 %2 %3"=="secrets versions describe" goto secret
set "name=%~3"
if "%~2"=="jobs" set "name=%~4"
:next
if "%~1"=="" goto done
if "%~1"=="--env-vars-file" copy /y "%~2" "%~dp0%name%.yaml" >nul
shift /1
goto next
:done
if exist "%~dp0fail-%name%" exit /b 1
exit /b 0
:secret
if not exist "%~dp0%6.state" exit /b 1
type "%~dp0%6.state"
exit /b 0
'@
# El mismo doble como gcloud.ps1: el SDK real trae los dos y Windows PowerShell prefiere el .ps1.
$gcloudPs1Stub = @'
$data = Split-Path -Parent $PSScriptRoot
Add-Content -Path "$data\calls.log" -Value "gcloud $($args -join ' ')" -Encoding Ascii
if ("$($args[0..2])" -eq 'secrets versions describe') {
    if (-not (Test-Path "$data\$($args[5]).state")) { exit 1 }
    Get-Content "$data\$($args[5]).state"
    exit 0
}
$name = if ($args[1] -eq 'jobs') { $args[3] } else { $args[2] }
$at = [array]::IndexOf($args, '--env-vars-file')
if ($at -ge 0) { Copy-Item $args[$at + 1] "$data\$name.yaml" -Force }
if (Test-Path "$data\fail-$name") { exit 1 }
exit 0
'@
$dockerStub = @'
@echo off
echo docker %*>>"%~dp0calls.log"
exit /b 0
'@

$secrets = 'ryva-jwt-secret-key', 'ryva-mysql-password', 'ryva-redis-password', 'ryva-internal-service-token',
    'ryva-telegram-bot-token', 'ryva-telegram-webhook-secret'
$secretKeys = 'JWT_SECRET_KEY', 'MYSQL_PASSWORD', 'REDIS_PASSWORD', 'INTERNAL_SERVICE_TOKEN',
    'TELEGRAM_BOT_TOKEN', 'TELEGRAM_WEBHOOK_SECRET'
$good = @{
    ProjectId = 'p'; Tag = 't'; SqlPrivateIp = '10.0.0.2'; RedisHost = '10.0.0.3'; TelegramAdminChatId = '1'
    Domain = 'ejemplo.test'; AdminEmail = 'a@ejemplo.test'
}

function Set-Stub([string]$Path, [string]$Text) {
    # cmd.exe solo encuentra bien las etiquetas de `goto` con finales CRLF.
    [IO.File]::WriteAllText($Path, ($Text -replace "`r?`n", "`r`n"), [Text.Encoding]::ASCII)
}

function Assert-UsesStub([string]$Tool, [string]$Expected) {
    $source = (Get-Command $Tool).Source
    if ($source -ne $Expected) { throw "$Tool resuelve a $source, no al doble $Expected" }
}

function Read-Utf8([string]$Path) { [IO.File]::ReadAllText($Path, (New-Object Text.UTF8Encoding $false)) }

function Test-Case {
    param([string]$Name, [hashtable]$Params = @{}, [hashtable]$States = @{}, [string[]]$Switches = @(),
        [string[]]$ErrorHas = @(), [string]$CallsHave = '', [string[]]$CallsLack = @(), [switch]$NoCalls,
        [string]$Fail = '', [string]$OutputHas = '', [string[]]$Yaml = @(), [int]$YamlCount = -1, [string]$Script = $deploy)
    foreach ($filter in '*.state', '*.yaml', 'fail-*') { Get-ChildItem $stubs -Filter $filter | Remove-Item }
    Get-ChildItem $envTemp | Remove-Item
    if ($Fail) { Set-Content -Path (Join-Path $stubs "fail-$Fail") -Value '' }
    foreach ($s in $secrets) {
        $state = if ($States.ContainsKey($s)) { $States[$s] } else { 'ENABLED' }
        if ($state) { Set-Content -Path (Join-Path $stubs "$s.state") -Value $state -Encoding Ascii }
    }
    Set-Content -Path $callLog -Value '' -Encoding Ascii
    $arguments = $good.Clone()
    foreach ($key in $Params.Keys) { $arguments[$key] = $Params[$key] }
    foreach ($switch in $Switches) { $arguments[$switch.TrimStart('-')] = $true }
    $message = ''
    $output = ''
    try { $output = & $Script @arguments 6>&1 | Out-String -Width 4096 } catch { $message = $_.Exception.Message }
    $calls = (Get-Content $callLog -Raw).Trim()

    $problems = @()
    if ($ErrorHas.Count -eq 0 -and $message) { $problems += "error inesperado: $message" }
    if ($ErrorHas.Count -gt 0 -and -not $message) { $problems += 'no fallo' }
    foreach ($text in $ErrorHas) { if (-not $message.Contains($text)) { $problems += "el error no menciona '$text': $message" } }
    if ($NoCalls -and $calls) { $problems += "ejecuto $(@($calls -split "`n").Count) comando(s)" }
    if ($CallsHave -and -not $calls.Contains($CallsHave)) { $problems += "no llego a '$CallsHave'" }
    foreach ($text in $CallsLack) { if ($calls.Contains($text)) { $problems += "ejecuto '$text'" } }
    if ($OutputHas -and -not $output.Contains($OutputHas)) { $problems += "la salida no muestra '$OutputHas'" }

    $captured = @(Get-ChildItem $stubs -Filter '*.yaml')
    if ($YamlCount -ge 0 -and $captured.Count -ne $YamlCount) { $problems += "$($captured.Count) YAML capturados, no $YamlCount" }
    foreach ($service in $Yaml) {
        $file = Join-Path $stubs "ryva-$service.yaml"
        if (-not (Test-Path $file)) { $problems += "ryva-$service no recibio --env-vars-file"; continue }
        # Bytes, no texto: detecta un BOM o una codificacion distinta. La referencia puede tener CRLF por git.
        $expected = [Text.Encoding]::UTF8.GetBytes((Read-Utf8 (Join-Path $references "$service.yaml")).Replace("`r`n", "`n"))
        if ([BitConverter]::ToString([IO.File]::ReadAllBytes($file)) -ne [BitConverter]::ToString($expected)) {
            $problems += "ryva-$service.yaml difiere de su referencia: $(Read-Utf8 $file)"
        }
    }
    foreach ($file in $captured) {
        foreach ($key in $secretKeys) { if ((Read-Utf8 $file.FullName).Contains($key)) { $problems += "$($file.Name) lleva $key" } }
    }
    $left = @(Get-ChildItem $envTemp -Filter 'ryva-env-*')
    if ($left.Count -gt 0) { $problems += "quedaron $($left.Count) archivo(s) de variables sin borrar" }

    if ($problems.Count -eq 0) { Write-Host "OK    $Name"; return }
    $script:failures++
    Write-Host "FALLO $Name - $($problems -join '; ')"
}

try {
    foreach ($dir in $stubs, $ps1Stubs, $envTemp) { New-Item -ItemType Directory -Path $dir | Out-Null }
    Set-Stub (Join-Path $stubs 'gcloud.cmd') $gcloudStub
    Set-Stub (Join-Path $stubs 'docker.cmd') $dockerStub
    Set-Stub (Join-Path $ps1Stubs 'gcloud.ps1') $gcloudPs1Stub
    $env:TEMP = $envTemp
    $env:TMP = $envTemp
    $cmdPath = "$stubs;$env:SystemRoot\System32"
    $env:PATH = $cmdPath
    Assert-UsesStub 'gcloud' (Join-Path $stubs 'gcloud.cmd')
    Assert-UsesStub 'docker' (Join-Path $stubs 'docker.cmd')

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
    Test-Case 'sin -Execute muestra las variables' -NoCalls -OutputHas "TRUSTED_PROXY_CIDRS: '0.0.0.0/0,::/0'"

    # Valor con todo lo que rompe a cmd.exe o a YAML; [char]0xF1 = n con tilde (este archivo es ASCII).
    $weird = @{ TelegramAdminChatId = "-100: 'x' #1 ^&@ " + [char]0xF1 }
    foreach ($kind in 'cmd', 'ps1') {
        if ($kind -eq 'ps1') {
            $env:PATH = "$ps1Stubs;$cmdPath"
            Assert-UsesStub 'gcloud' (Join-Path $ps1Stubs 'gcloud.ps1')
        }
        Test-Case "gcloud.$kind recibe las variables intactas" -Params $weird -Switches $run -YamlCount 8 `
            -Yaml 'identity', 'notification-worker' -CallsLack '--set-env-vars', '^@^'
        Test-Case "gcloud.$kind falla en un servicio" -Switches $run -Fail 'ryva-orders' -YamlCount 4 `
            -ErrorHas '(1)', 'ryva-orders' -CallsLack 'run deploy ryva-kitchen'
        Test-Case "gcloud.$kind falla en la migracion" -Switches $run -Fail 'ryva-migrate' -YamlCount 1 `
            -ErrorHas '(1)', 'ryva-migrate' -CallsLack 'run deploy'
    }
    $env:PATH = $cmdPath

    # Copia del kit con un secreto colado en cloudrun.env.
    $badKit = Join-Path $stubs 'kit\deploy\gcp'
    New-Item -ItemType Directory -Path $badKit | Out-Null
    Copy-Item $deploy $badKit
    # El segundo no lo monta deploy.ps1: se reconoce por el nombre.
    foreach ($key in 'JWT_SECRET_KEY', 'MYSQL_ROOT_PASSWORD') {
        $leaky = (Read-Utf8 (Join-Path $root 'deploy\gcp\cloudrun.env')).Replace('MYSQL_USER=', "$key=x`nMYSQL_USER=")
        [IO.File]::WriteAllText((Join-Path $badKit 'cloudrun.env'), $leaky)
        Test-Case "$key en cloudrun.env" -Script (Join-Path $badKit 'deploy.ps1') -Switches $run -ErrorHas $key -NoCalls
    }
}
finally {
    $env:PATH, $env:TEMP, $env:TMP = $oldPath, $oldTemp, $oldTmp
    if (Test-Path $stubs) { Remove-Item -Recurse -Force $stubs }
}

if ($script:failures -gt 0) { Write-Host "$($script:failures) caso(s) con fallo"; exit 1 }
Write-Host 'OK: preflight y variables verificados con dobles (sin tocar GCP ni Docker)'
exit 0
