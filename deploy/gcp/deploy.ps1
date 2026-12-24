<#
.SYNOPSIS
  Despliega RYVA BURGERS en Cloud Run detrás de un balanceador HTTPS externo.

.DESCRIPTION
  Por defecto NO ejecuta nada: imprime los comandos (modo -WhatIf). Solo con -Execute llama a
  docker/gcloud, y aun así -WhatIf manda. La infraestructura base (VPC, Cloud SQL, Memorystore,
  secretos, cuenta de servicio) se crea antes siguiendo deploy/gcp/README.md.

.EXAMPLE
  .\deploy\gcp\deploy.ps1 -ProjectId mi-proyecto -Tag v1
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)] [string]$ProjectId,
    [Parameter(Mandatory)] [string]$Tag,
    [string]$Region = 'us-central1',
    [string]$Repository = 'ryva',
    [string]$Network = 'ryva-vpc',
    [string]$Subnet = 'ryva-run',
    [string]$ServiceAccountName = 'ryva-run',
    [string]$SqlPrivateIp = '<CLOUD_SQL_PRIVATE_IP>',
    [string]$RedisHost = '<MEMORYSTORE_HOST>',
    [string]$TelegramAdminChatId = '<TELEGRAM_ADMIN_CHAT_ID>',
    [string]$Domain = '<DOMINIO>',
    [string]$AdminEmail = '<CORREO_ADMIN>',
    [string]$AdminName = 'Administrador',
    [switch]$Execute,
    [switch]$SkipBuild,
    [switch]$SkipLoadBalancer,
    [switch]$RunBootstrapAdmin
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$SaEmail = "$ServiceAccountName@$ProjectId.iam.gserviceaccount.com"
$Placeholders = @{
    '{{SQL_PRIVATE_IP}}'         = $SqlPrivateIp
    '{{REDIS_HOST}}'             = $RedisHost
    '{{TELEGRAM_ADMIN_CHAT_ID}}' = $TelegramAdminChatId
    '{{PROJECT_ID}}'             = $ProjectId
}

# Secretos: solo referencias a Secret Manager (nombre:versión), nunca valores.
$CommonSecrets = @(
    'JWT_SECRET_KEY=ryva-jwt-secret-key:latest',
    'MYSQL_PASSWORD=ryva-mysql-password:latest',
    'REDIS_PASSWORD=ryva-redis-password:latest',
    'INTERNAL_SERVICE_TOKEN=ryva-internal-service-token:latest'
)
$TelegramSecrets = @(
    'TELEGRAM_BOT_TOKEN=ryva-telegram-bot-token:latest',
    'TELEGRAM_WEBHOOK_SECRET=ryva-telegram-webhook-secret:latest'
)

# Contexto de build igual que docker-compose.yml.
$Builds = @{
    'identity'            = @('-f', 'services/identity/Dockerfile', 'services')
    'catalog'             = @('-f', 'services/catalog/Dockerfile', 'services')
    'orders'              = @('-f', 'services/orders/Dockerfile', 'services')
    'kitchen'             = @('-f', 'services/kitchen/Dockerfile', 'services')
    'notification-worker' = @('-f', 'services/notification-worker/Dockerfile', 'services')
    'admin-api'           = @('-f', 'services/admin-api/Dockerfile', '.')
    'web'                 = @('--target', 'web', 'frontend')
}

$Services = @(
    @{ Name = 'identity'; Port = 8000; Vpc = $true; Secrets = $CommonSecrets; Flags = @() }
    @{ Name = 'catalog'; Port = 8000; Vpc = $true; Secrets = $CommonSecrets; Flags = @() }
    @{ Name = 'orders'; Port = 8000; Vpc = $true; Secrets = $CommonSecrets; Flags = @() }
    @{ Name = 'kitchen'; Port = 8000; Vpc = $true; Secrets = $CommonSecrets; Flags = @('--timeout', '3600', '--no-cpu-throttling') }
    @{ Name = 'notification-worker'; Port = 8000; Vpc = $true; Secrets = ($CommonSecrets + $TelegramSecrets); Flags = @('--min-instances', '1', '--max-instances', '1', '--no-cpu-throttling') }
    @{ Name = 'admin-api'; Port = 8000; Vpc = $true; Secrets = $CommonSecrets; Flags = @() }
    @{ Name = 'web'; Port = 80; Vpc = $false; Secrets = @(); Flags = @() }
)

function Invoke-Step {
    param([string]$Exe, [string[]]$Arguments)
    $shown = ($Arguments | ForEach-Object { if ($_ -match '[\s;]') { "'$_'" } else { $_ } }) -join ' '
    if (-not $Execute -or $WhatIfPreference) {
        Write-Host "[WhatIf] $Exe $shown"
        return
    }
    Write-Host "> $Exe $shown"
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Falló ($LASTEXITCODE): $Exe $shown" }
}

function Expand-Placeholders([string]$Text) {
    foreach ($key in $Placeholders.Keys) { $Text = $Text.Replace($key, $Placeholders[$key]) }
    return $Text
}

function Read-EnvSections {
    $sections = @{}
    $current = $null
    foreach ($raw in Get-Content -Encoding UTF8 (Join-Path $PSScriptRoot 'cloudrun.env')) {
        $line = $raw.Trim()
        if ($line -eq '' -or $line.StartsWith('#')) { continue }
        if ($line -match '^\[(.+)\]$') { $current = $Matches[1]; $sections[$current] = [ordered]@{}; continue }
        $key, $value = $line.Split('=', 2)
        $sections[$current][$key.Trim()] = Expand-Placeholders $value.Trim()
    }
    return $sections
}

$EnvSections = Read-EnvSections

# Variables de [common] más las del servicio. Un secreto aquí acabaría en disco y en claro: se rechaza.
function Get-EnvVars([string]$Service) {
    $forbidden = @($CommonSecrets + $TelegramSecrets | ForEach-Object { $_.Split('=', 2)[0] })
    $merged = [ordered]@{}
    foreach ($section in @('common', $Service)) {
        if ($EnvSections.Contains($section)) {
            foreach ($key in $EnvSections[$section].Keys) { $merged[$key] = $EnvSections[$section][$key] }
        }
    }
    $leaked = @($merged.Keys | Where-Object { $forbidden -contains $_ -or $_ -match 'PASSWORD|SECRET|TOKEN|_KEY$' })
    if ($leaked.Count -gt 0) { throw "cloudrun.env no puede llevar secretos: $($leaked -join ', '). Van en Secret Manager." }
    return $merged
}

# YAML con todos los valores entre comillas simples: solo `'` necesita escape y "3306" sigue siendo texto.
function ConvertTo-EnvYaml($Vars) {
    $lines = foreach ($key in $Vars.Keys) {
        if ($Vars[$key] -match '[\x00-\x1F\x7F]') { throw "$key tiene un salto de línea o un carácter de control." }
        "${key}: '$($Vars[$key].Replace("'", "''"))'`n"
    }
    return -join $lines
}

# Añade --env-vars-file con un YAML temporal y lo borra siempre. En la línea de comandos los valores se
# romperían: si gcloud se resuelve como gcloud.cmd, cmd.exe interpreta `^`, `&` y `%`.
function Invoke-GcloudWithEnv {
    param([string]$Service, [string[]]$Arguments)
    if (-not $Execute -or $WhatIfPreference) {
        Invoke-Step 'gcloud' ($Arguments + @('--env-vars-file', '<temporal>'))
        $EnvYaml[$Service].TrimEnd("`n").Split("`n") | ForEach-Object { Write-Host "             $_" }
        return
    }
    # La extensión importa: gcloud también admite el formato .env.
    $file = Join-Path ([IO.Path]::GetTempPath()) "ryva-env-$Service-$([guid]::NewGuid().ToString('N')).yaml"
    try {
        [IO.File]::WriteAllText($file, $EnvYaml[$Service], (New-Object Text.UTF8Encoding $false))
        Invoke-Step 'gcloud' ($Arguments + @('--env-vars-file', $file))
    }
    finally {
        # Un fallo al borrar avisa, pero no tapa el error de gcloud.
        try { if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file -Force } }
        catch { Write-Warning "No se pudo borrar ${file}: $($_.Exception.Message)" }
    }
}

function Get-Image([string]$Name) {
    return "$Region-docker.pkg.dev/$ProjectId/$Repository/${Name}:$Tag"
}

function Deploy-Service {
    param([hashtable]$Svc)
    $a = @('run', 'deploy', "ryva-$($Svc.Name)", '--project', $ProjectId, '--region', $Region,
        '--image', (Get-Image $Svc.Name), '--port', [string]$Svc.Port,
        '--ingress', 'internal-and-cloud-load-balancing', '--allow-unauthenticated',
        '--service-account', $SaEmail)
    if ($Svc.Vpc) { $a += @('--network', $Network, '--subnet', $Subnet, '--vpc-egress', 'private-ranges-only') }
    if ($Svc.Secrets.Count -gt 0) { $a += @('--set-secrets', ($Svc.Secrets -join ',')) }
    $a += $Svc.Flags
    if ($EnvYaml.Contains($Svc.Name)) { Invoke-GcloudWithEnv $Svc.Name $a } else { Invoke-Step 'gcloud' $a }
}

# Con -Execute no se arranca nada si algún parámetro está vacío o sigue con su valor de ejemplo (<...>).
function Assert-DeployInputs {
    if (-not $Execute -or $WhatIfPreference) { return }
    $inputs = [ordered]@{
        ProjectId           = $ProjectId
        Tag                 = $Tag
        Region              = $Region
        Repository          = $Repository
        Network             = $Network
        Subnet              = $Subnet
        ServiceAccountName  = $ServiceAccountName
        SqlPrivateIp        = $SqlPrivateIp
        RedisHost           = $RedisHost
        TelegramAdminChatId = $TelegramAdminChatId
        AdminEmail          = $AdminEmail   # el job ryva-bootstrap-admin se crea siempre
        AdminName           = $AdminName
    }
    if (-not $SkipLoadBalancer) { $inputs['Domain'] = $Domain }
    $missing = @($inputs.Keys | Where-Object { [string]::IsNullOrWhiteSpace($inputs[$_]) -or $inputs[$_] -match '^<.+>$' })
    if ($missing.Count -gt 0) {
        throw "Faltan valores reales para: -$($missing -join ', -'). No se ejecutó ningún comando."
    }
}

# Antes de construir nada: la versión `latest` de cada secreto montado con --set-secrets debe existir y
# estar ENABLED (`latest` es la más reciente, aunque esté deshabilitada o destruida).
# `versions describe` solo lee metadatos; nunca imprime el valor.
function Test-SecretsExist {
    $bad = @()
    foreach ($ref in ($CommonSecrets + $TelegramSecrets)) {
        $name = $ref.Split('=', 2)[1].Split(':')[0]
        $describe = @('secrets', 'versions', 'describe', 'latest', '--secret', $name, '--project', $ProjectId, '--format', 'value(state)')
        if (-not $Execute -or $WhatIfPreference) { Invoke-Step 'gcloud' $describe; continue }
        Write-Host "> gcloud $($describe -join ' ')"
        $state = "$(& gcloud @describe)".Trim()
        if ($LASTEXITCODE -ne 0) { $state = 'NO ENCONTRADO' }
        if ($state -ne 'ENABLED') { $bad += "$name ($state)" }
    }
    if ($bad.Count -gt 0) { throw "Secretos sin versión latest habilitada: $($bad -join ', '). No se construyó ni desplegó nada." }
}

$Where = @('--project', $ProjectId, '--region', $Region)
$JobCommon = $Where + @('--service-account', $SaEmail, '--network', $Network, '--subnet', $Subnet,
    '--vpc-egress', 'private-ranges-only',
    '--set-secrets', ($CommonSecrets -join ','), '--max-retries', '0', '--task-timeout', '600s')

Assert-DeployInputs

# Se prepara todo antes del primer comando: un valor inválido no deja el despliegue a medias.
$EnvYaml = @{}
foreach ($svc in $Services) { if ($svc.Vpc) { $EnvYaml[$svc.Name] = ConvertTo-EnvYaml (Get-EnvVars $svc.Name) } }

Push-Location $RepoRoot
try {
    Write-Host '== 0. Preflight: secretos en Secret Manager'
    Test-SecretsExist

    if (-not $SkipBuild) {
        Write-Host '== 1. Imágenes en Artifact Registry'
        Invoke-Step 'gcloud' @('auth', 'configure-docker', "$Region-docker.pkg.dev", '--quiet')
        foreach ($svc in $Services) {
            Invoke-Step 'docker' (@('build', '-t', (Get-Image $svc.Name)) + $Builds[$svc.Name])
            Invoke-Step 'docker' @('push', (Get-Image $svc.Name))
        }
    }

    Write-Host '== 2. Migraciones (obligatorio antes de desplegar servicios)'
    Invoke-GcloudWithEnv 'admin-api' (@('run', 'jobs', 'deploy', 'ryva-migrate', '--image', (Get-Image 'admin-api'), '--command', 'alembic', '--args', 'upgrade,head') + $JobCommon)
    Invoke-Step 'gcloud' (@('run', 'jobs', 'execute', 'ryva-migrate', '--wait') + $Where)

    Write-Host '== 3. Servicios Cloud Run'
    foreach ($svc in $Services) { Deploy-Service $svc }

    Write-Host '== 4. Primer ADMIN (la contraseña de un solo uso sale UNA vez en el log del job)'
    Invoke-GcloudWithEnv 'admin-api' (@('run', 'jobs', 'deploy', 'ryva-bootstrap-admin', '--image', (Get-Image 'admin-api'), '--command', 'python', '--args', "-m,backend.scripts.bootstrap_admin,--email,$AdminEmail,--nombre,$AdminName") + $JobCommon)
    if ($RunBootstrapAdmin) {
        Invoke-Step 'gcloud' (@('run', 'jobs', 'execute', 'ryva-bootstrap-admin', '--wait') + $Where)
    }

    if (-not $SkipLoadBalancer) {
        Write-Host '== 5. Balanceador HTTPS externo (NEG serverless por servicio)'
        foreach ($svc in $Services) {
            $neg = "ryva-$($svc.Name)-neg"
            $backend = "ryva-$($svc.Name)-backend"
            Invoke-Step 'gcloud' (@('compute', 'network-endpoint-groups', 'create', $neg, '--network-endpoint-type', 'serverless', '--cloud-run-service', "ryva-$($svc.Name)") + $Where)
            Invoke-Step 'gcloud' @('compute', 'backend-services', 'create', $backend, '--global', '--load-balancing-scheme', 'EXTERNAL_MANAGED', '--project', $ProjectId)
            Invoke-Step 'gcloud' @('compute', 'backend-services', 'add-backend', $backend, '--global', '--network-endpoint-group', $neg, '--network-endpoint-group-region', $Region, '--project', $ProjectId)
        }
        $urlmap = Join-Path ([IO.Path]::GetTempPath()) 'ryva-urlmap.yaml'
        $rendered = Expand-Placeholders ([IO.File]::ReadAllText((Join-Path $PSScriptRoot 'urlmap.yaml')))
        if ($Execute -and -not $WhatIfPreference) { [IO.File]::WriteAllText($urlmap, $rendered, (New-Object Text.UTF8Encoding $false)) }
        Invoke-Step 'gcloud' @('compute', 'url-maps', 'import', 'ryva-urlmap', '--source', $urlmap, '--global', '--quiet', '--project', $ProjectId)
        Invoke-Step 'gcloud' @('compute', 'ssl-certificates', 'create', 'ryva-cert', '--domains', $Domain, '--global', '--project', $ProjectId)
        Invoke-Step 'gcloud' @('compute', 'target-https-proxies', 'create', 'ryva-https-proxy', '--url-map', 'ryva-urlmap', '--ssl-certificates', 'ryva-cert', '--global', '--project', $ProjectId)
        Invoke-Step 'gcloud' @('compute', 'addresses', 'create', 'ryva-ip', '--global', '--project', $ProjectId)
        Invoke-Step 'gcloud' @('compute', 'forwarding-rules', 'create', 'ryva-https', '--global', '--load-balancing-scheme', 'EXTERNAL_MANAGED', '--address', 'ryva-ip', '--target-https-proxy', 'ryva-https-proxy', '--ports', '443', '--project', $ProjectId)
    }
}
finally {
    Pop-Location
}

if (-not $Execute -or $WhatIfPreference) {
    Write-Host ''
    Write-Host 'Modo -WhatIf: no se ejecutó nada. Revisa los comandos y repite con -Execute.'
}
