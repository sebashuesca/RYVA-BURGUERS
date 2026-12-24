# Despliegue en GCP (Cloud Run + balanceador HTTPS)

Runbook del kit `deploy/gcp/`. **Nada aquí se ejecuta solo**: `deploy.ps1` imprime los comandos
por defecto (modo `-WhatIf`) y solo llama a `docker`/`gcloud` con `-Execute`. Crear recursos
cuesta dinero: hazlo solo con la aprobación del responsable del proyecto.

## Arquitectura

```
Internet ─HTTPS─> Balanceador externo (EXTERNAL_MANAGED, certificado gestionado)
                    ├─ /                    -> ryva-web           (SPA, nginx)
                    ├─ /api/identity/*      -> ryva-identity      ┐
                    ├─ /api/catalog/*       -> ryva-catalog       │ pathPrefixRewrite "/"
                    ├─ /api/orders/*        -> ryva-orders        │ (urlmap.yaml)
                    ├─ /api/kitchen/*       -> ryva-kitchen       │
                    ├─ /api/notifications/* -> ryva-notification-worker
                    └─ /api/admin/*         -> ryva-admin-api     ┘
Cloud Run ─Direct VPC egress (private-ranges-only)─> Cloud SQL MySQL 8 (IP privada) + Memorystore Redis 7
```

- Todos los servicios: `--ingress internal-and-cloud-load-balancing` y `--allow-unauthenticated`
  (la autenticación es la de la app; el ingreso impide saltarse el balanceador).
- `identity` lee la IP real de `X-Forwarded-For` (`CLIENT_IP_HEADER=x-forwarded-for`,
  `TRUSTED_PROXY_HOPS=2`) y confía en cualquier par TCP (`TRUSTED_PROXY_CIDRS=0.0.0.0/0,::/0`):
  esto es correcto **solo** porque el ingreso está restringido al balanceador. Si se abre el
  ingreso, hay que quitar esa variable.
- `kitchen`: `--timeout 3600 --no-cpu-throttling` (stream SSE de hasta 60 min + suscriptor Redis
  en segundo plano). El cliente reconecta y re-sincroniza solo.
- `notification-worker`: `--min-instances 1 --max-instances 1 --no-cpu-throttling` (un único
  poller del outbox).
- Variables no secretas en `cloudrun.env`; los 6 secretos salen de Secret Manager con
  `--set-secrets`. `DATABASE_URL` no se usa: el host privado de Cloud SQL va en `MARIADB_HOST`.

## 1. Prerrequisitos (una vez, a mano)

```powershell
$P = "mi-proyecto"; $R = "us-central1"
gcloud services enable run.googleapis.com sqladmin.googleapis.com redis.googleapis.com `
  secretmanager.googleapis.com artifactregistry.googleapis.com compute.googleapis.com `
  servicenetworking.googleapis.com --project $P
gcloud artifacts repositories create ryva --repository-format docker --location $R --project $P
gcloud compute networks create ryva-vpc --subnet-mode custom --project $P
gcloud compute networks subnets create ryva-run --network ryva-vpc --range 10.10.0.0/24 --region $R --project $P
```

- **Cloud SQL** MySQL 8.4 LTS (`--database-version=MYSQL_8_4 --edition=enterprise`) con IP privada en
  `ryva-vpc` (acceso a servicios privados), base `ryva_burgers` y usuario `ryva_app`. Anota la IP
  privada (`-SqlPrivateIp`).
  - `--edition=enterprise` es obligatorio aquí: sin él, 8.4 se crea en Enterprise Plus, más cara y
    con otros tipos de máquina.
  - Parche verificado: `8.4.13` (`docker-compose.yml`, servicio `mysql8`, con
    `scripts/check_mysql8_migrations.ps1`). `MYSQL_8_4` no fija el parche: lo elige Cloud SQL. Tras
    crear la instancia, `gcloud sql instances describe <instancia> --format "value(databaseInstalledVersion)"`
    debe dar ese parche; si no, cambia la imagen de compose y repite la verificación antes de migrar.
  - **Comprobar con `gcloud` real antes de `-Execute`:** estos valores salen de la documentación de
    Google (2026-12-22), no de una ejecución. Confirma con `gcloud sql instances create --help` que
    acepta `MYSQL_8_4` y `--edition=enterprise`.
  - 8.4 usa `caching_sha2_password` y no permite cuentas nuevas con `mysql_native_password`; PyMySQL
    lo soporta gracias a `cryptography` (verificado contra 8.4.13).
- **Memorystore** Redis 7 en `ryva-vpc` con AUTH activado. Anota el host (`-RedisHost`); la
  cadena AUTH se guarda como secreto `ryva-redis-password`.
- **Cuenta de servicio** `ryva-run` con `roles/secretmanager.secretAccessor` (y nada más).

## 2. Secretos

Créalos leyendo el valor de la consola o de un archivo temporal, **nunca** escribiéndolo en
la línea de comandos ni en este repositorio:

| Variable                  | Secreto                         | Servicios                 |
|---------------------------|---------------------------------|---------------------------|
| `JWT_SECRET_KEY`          | `ryva-jwt-secret-key`           | todos los de API + jobs   |
| `MYSQL_PASSWORD`          | `ryva-mysql-password`           | todos los de API + jobs   |
| `REDIS_PASSWORD`          | `ryva-redis-password`           | todos los de API + jobs   |
| `INTERNAL_SERVICE_TOKEN`  | `ryva-internal-service-token`   | todos los de API + jobs   |
| `TELEGRAM_BOT_TOKEN`      | `ryva-telegram-bot-token`       | notification-worker       |
| `TELEGRAM_WEBHOOK_SECRET` | `ryva-telegram-webhook-secret`  | notification-worker       |

```powershell
Read-Host -AsSecureString "valor" | ForEach-Object {
  [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($_))
} | gcloud secrets create ryva-jwt-secret-key --data-file=- --project $P
```

## 3. Revisar y desplegar

```powershell
.\deploy\gcp\deploy.ps1 -ProjectId $P -Region $R -Tag v1 -SqlPrivateIp <ip> -RedisHost <host> `
  -TelegramAdminChatId <chat> -Domain <dominio> -AdminEmail <correo>          # solo imprime
.\deploy\gcp\deploy.ps1 ... -Execute                                           # ejecuta
```

Con `-Execute`, el script se niega a arrancar (sin ejecutar ningún comando) si algún parámetro
de texto está vacío, en blanco o sigue con su valor de ejemplo `<...>` (`-Domain` solo cuenta si
no se pasa `-SkipLoadBalancer`). También si `cloudrun.env` lleva un secreto. `scripts/check_deploy_preflight.ps1`
prueba estas negativas y el archivo de variables con `gcloud` y `docker` falsos, sin tocar GCP.

Orden que sigue el script:

0. Preflight: `gcloud secrets versions describe latest` para los 6 secretos (solo metadatos).
   Exige `state=ENABLED`: si alguno falta o su versión `latest` está `DISABLED` o `DESTROYED`, los
   nombra todos y se detiene antes de construir nada.
1. Construye y sube las 7 imágenes (`-SkipBuild` para omitirlo).
2. Job `ryva-migrate` (imagen `admin-api`, `alembic upgrade head`) y **espera** a que termine:
   ningún servicio se despliega con el esquema viejo.
3. Despliega los 7 servicios.
4. Crea el job `ryva-bootstrap-admin` (imagen `admin-api`); con `-RunBootstrapAdmin` lo ejecuta.
   La contraseña de un solo uso aparece **una vez** en el log del job: entra enseguida, el
   sistema obliga a rotarla en el primer login, y restringe quién puede leer esos logs.
5. Balanceador: NEG serverless + backend por servicio, `urlmap.yaml`, certificado gestionado
   para `-Domain`, proxy HTTPS, IP global y regla de reenvío 443 (`-SkipLoadBalancer` para
   omitirlo en redespliegues).

Después: apunta el DNS del dominio a la IP `ryva-ip` y espera a que el certificado pase a
`ACTIVE`. Registra el webhook de Telegram en
`https://<dominio>/api/notifications/webhook/telegram` con `setWebhook`, pasando como
`secret_token` el mismo valor guardado en `ryva-telegram-webhook-secret`.

## Primer despliegue: lista de comprobación

1. Recursos de §1 creados (VPC, Cloud SQL `MYSQL_8_4` edición `enterprise` con IP privada,
   Memorystore con AUTH), con la versión y la edición comprobadas contra `gcloud` real (§1).
2. Los 6 secretos de §2 creados en Secret Manager.
3. La cuenta de servicio `ryva-run` tiene `roles/secretmanager.secretAccessor` (y nada más).
4. `deploy.ps1` **sin** `-Execute` (equivale a `-WhatIf`) con los valores reales: revisa cada
   comando impreso, en especial `--ingress internal-and-cloud-load-balancing` y `--set-secrets`.
   - Las variables no secretas van en un YAML temporal por servicio (`--env-vars-file`), que el script
     borra siempre; en este modo se imprimen debajo de cada comando. Está probado con dobles
     `gcloud.cmd` y `gcloud.ps1`, no con la CLI real.
   - **Comprobar con `gcloud` real antes de `-Execute`:** `gcloud run deploy --help` y
     `gcloud run jobs deploy --help` listan `--env-vars-file`. La documentación no dice si se combina con
     `--set-secrets`: tras crear el job `ryva-migrate`, `gcloud run jobs describe ryva-migrate --region $R`
     debe mostrar las variables **y** los 4 secretos.
   - `deploy.ps1` corre en modo estricto, y Windows PowerShell prefiere `gcloud.ps1`, que lo hereda. Antes de
     `-Execute`, comprueba que el SDK real lo soporta:
     `powershell -Command "Set-StrictMode -Version Latest; $ErrorActionPreference='Stop'; gcloud version"`.
5. Aprobación explícita del responsable del proyecto (crear recursos cuesta dinero).
6. `deploy.ps1 ... -Execute`: preflight → imágenes → job `ryva-migrate` → servicios → balanceador.
7. `deploy.ps1 ... -SkipBuild -SkipLoadBalancer -RunBootstrapAdmin -Execute` para crear el primer
   ADMIN; lee la contraseña de un solo uso en el log del job y rótala enseguida.
8. Haz las comprobaciones de la sección final, incluida la de la IP del cliente.

## Redespliegue

```powershell
.\deploy\gcp\deploy.ps1 -ProjectId $P -Tag v2 ... -SkipLoadBalancer -Execute
```

El job de migraciones corre siempre antes de los servicios. Si una migración falla, el script
se detiene y los servicios siguen en la versión anterior.

## Comprobaciones tras desplegar

- `curl -I https://<dominio>/` → `200`, `Cache-Control: no-cache` y las cabeceras `Content-Security-Policy`, `X-Frame-Options: DENY` y `X-Content-Type-Options: nosniff` (las pone el propio contenedor `web`: en GCP no hay gateway nginx).
- `https://<dominio>/api/catalog/menu` → `200`.
- Los `*.run.app` de cada servicio responden `404`/`403` desde Internet (ingreso restringido).
- Login con 6 contraseñas erróneas desde la misma IP → `429` con `Retry-After`; desde otra IP
  sigue permitido (prueba de que se usa la IP del cliente y no la del balanceador).
- Repite los 6 intentos enviando cada vez un `X-Forwarded-For: 203.0.113.<n>` distinto y
  falsificado → igualmente `429`: identity toma la entrada que añade el balanceador
  (`CLIENT_IP_HEADER=x-forwarded-for`, `TRUSTED_PROXY_HOPS=2`, contando desde la derecha) e
  ignora la que pone el cliente. Si **no** se bloquea, revisa esas dos variables antes de
  abrir el servicio al público.
- `TRUSTED_PROXY_CIDRS=0.0.0.0/0,::/0` solo es válido mientras el ingreso de `ryva-identity`
  sea `internal-and-cloud-load-balancing`: compruébalo con
  `gcloud run services describe ryva-identity --region $R --format "value(metadata.annotations)"`.
