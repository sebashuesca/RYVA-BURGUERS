/** Dirección del stack `ryva-e2e`. Las pruebas crean cuentas y pedidos: nunca contra otro equipo. */

export const BASE_URL = process.env.E2E_BASE_URL ?? "http://127.0.0.1:8090";

if (new URL(BASE_URL).hostname !== "127.0.0.1") {
  throw new Error(`Las pruebas E2E solo corren contra 127.0.0.1, no contra ${BASE_URL}`);
}

/** `global-setup.ts` deja aquí el token del ADMIN; los procesos de prueba lo heredan. */
export const ADMIN_TOKEN_VAR = "RYVA_E2E_ADMIN_TOKEN";
