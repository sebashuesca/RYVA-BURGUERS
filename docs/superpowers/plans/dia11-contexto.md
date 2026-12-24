# Día 11: checkpoint de contexto

Sirve para arrancar la siguiente sesión sin releer todo. Ante cualquier duda manda el código. Plan: `docs/superpowers/plans/2026-12-23-dia11-env-vars-file-y-e2e.md`. Siguen vigentes `dia10-contexto.md` §2 y lo que este cita.

## 1. Estado del repo (al 2026-12-23)

- Rama `feat/sprint01-fullstack-gcp`. Commits del Día 11 sobre `e2dd168`, en `origin` hasta el checkpoint (`e5fcc2d`). El arreglo de la bandeja va después: comprobar si está subido con `git status --short --branch`.

  | Commit | Contenido |
  |---|---|
  | `da39319` | Plan del Día 11 |
  | `32c89ca` | `deploy.ps1`: variables en un YAML temporal (`--env-vars-file`) |
  | `c23e2a0` | Stack Compose aislado `ryva-e2e` |
  | `1b7ba84` | Arnés de Playwright (`e2e/`) |
  | `a2128e3` | E2E: checkout `TRANSFER` y dos pestañas |
  | `57d6979` | E2E: POS y límites del `CASHIER` |
  | `2342ace` | E2E: KDS en vivo, resincronización y revocación |
  | `61bc677` | E2E: rotación y `429` |
  | `2382520` | Revalidación del stack E2E por encima del límite de lectura de la BD |
  | `6e58a27` | Correcciones de la revisión final (§3) |
  | `e5fcc2d` | Checkpoint |
  | (este) | La bandeja del ADMIN lista primero los pedidos más nuevos |

- Pruebas: **backend 388** (antes 376), **frontend 156** y **E2E 15**, dos vueltas seguidas en verde. `check_deploy_preflight.ps1` en verde.
- Único cambio de producto: el orden de `GET /api/admin/orders` (por la primera fecha del historial; `ORDERS` no guarda fecha). Sin migración ni cambios en la respuesta; los contratos del Día 10 siguen igual.

## 2. Lo nuevo

- **`deploy.ps1`:** un `ryva-env-<servicio>-<guid>.yaml` por comando en la carpeta temporal, UTF-8 sin BOM, borrado en `finally`. Los YAML se preparan antes del primer comando. `cloudrun.env` no admite los 6 secretos ni claves con `PASSWORD`, `SECRET`, `TOKEN` o terminadas en `_KEY`. El dry-run imprime las variables.
- **E2E:** `scripts/e2e_stack.ps1 -Action up|web|down` (proyecto `ryva-e2e`, puerto 8090, `.env.e2e` generado). Playwright 1.66.1 con el Edge instalado; 5 procesos en paralelo, sin reintentos.
- Cada prueba E2E se vio fallar con una mutación temporal del frontend (10 en total).
- El volumen local de desarrollo es **MariaDB 11.4**: el cambio a `mysql:8.4.13` solo afecta al verificador, que no guarda datos.

## 3. Revisión final independiente

Sin críticos. Corregidos en `6e58a27`:

1. La prueba del aviso atrasado podía liberar el evento de otro pedido y pasar sin probar nada.
2. `deploy.ps1` solo rechazaba los 6 secretos conocidos; `MYSQL_ROOT_PASSWORD` habría pasado.

## 4. Pendientes

- **Antes de `-Execute`, con la CLI real** (runbook, lista del primer despliegue): que `--env-vars-file` se combine con `--set-secrets`; que `gcloud.ps1` funcione en modo estricto; `MYSQL_8_4` con `--edition=enterprise`.
- `GET /api/admin/orders` devuelve los 200 pedidos más nuevos, sin paginación: con más de 200 en un filtro, los más antiguos no se ven y la pantalla no lo avisa.
- Un aviso atrasado del KDS muestra el estado viejo hasta la siguiente vuelta (≤ 30 s): los eventos no llevan versión.
- `e2e_stack.ps1`: variables `MYSQL_*` o `NGINX_PORT` exportadas en la terminal ganan a `.env.e2e`; borrar `.env.e2e` a mano exige `down` antes de `up`.
- `-AdminName` con comas o metacaracteres de `cmd` va en `--args`: usar un nombre simple.
- `deploy.ps1` usa `create` en el balanceador: repetirlo tras un fallo a medias choca con lo ya creado.
- Ningún endpoint cancela pedidos (`CANCELLED` solo existe en el modelo).
- Siguen los demás pendientes de `dia10-contexto.md` §4.

## 5. Siguiente paso exacto al abrir una sesión nueva

1. Leer este archivo, `README.md` y `deploy/gcp/README.md`.
2. `git status --short --branch` y correr las suites (388 / 156 / 15).
3. Si toca desplegar: seguir la lista del runbook, con las comprobaciones de §4 primero.
