import { defineConfig } from "@playwright/test";
import { BASE_URL } from "./support/env";

export default defineConfig({
  testDir: "./tests",
  globalSetup: "./global-setup.ts",
  // Cada prueba crea sus propias cuentas y pedidos: pueden correr a la vez sobre el mismo stack.
  // Casi todo su tiempo es espera (reintentos de 7 s, resincronización de 30 s), no CPU.
  fullyParallel: true,
  workers: 5,
  // Sin reintentos: una prueba que solo pasa a la segunda esconde un fallo.
  retries: 0,
  forbidOnly: true,
  timeout: 90_000,
  expect: { timeout: 10_000 },
  reporter: "list",
  use: {
    baseURL: BASE_URL,
    // Navegador ya instalado: no hace falta descargar el de Playwright.
    channel: process.env.E2E_CHANNEL ?? "msedge",
    trace: "retain-on-failure",
  },
});
