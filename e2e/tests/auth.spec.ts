/** Acceso del personal: rotación obligatoria y bloqueo por intentos. */

import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";
import { call, createStaff, newPassword } from "../support/api";
import { fillLogin, loginAs } from "../support/pages";

test("una cuenta nueva no puede hacer nada hasta rotar su contraseña", async ({ page }) => {
  const cashier = await createStaff("CASHIER", { rotated: false });
  await loginAs(page, cashier);
  await expect(page).toHaveURL("/staff/password");
  await page.goto("/staff/pos");
  await expect(page).toHaveURL("/staff/password");
  await expect(page.getByText("Antes de continuar debes elegir una contraseña nueva.")).toBeVisible();

  const oldToken = await page.evaluate(() => JSON.parse(sessionStorage.getItem("ryva.session")!).token);
  const blocked = await call("/api/kitchen/tickets", { token: oldToken });
  expect(blocked.status).toBe(403);
  expect(blocked.body.code).toBe("password_change_required");

  const next = newPassword();
  await page.getByLabel("Contraseña actual").fill(cashier.password);
  await page.getByLabel("Nueva contraseña", { exact: true }).fill(next);
  await page.getByLabel("Repite la nueva contraseña").fill(next);
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page).toHaveURL("/staff/pos");
  expect((await call("/api/kitchen/tickets", { token: oldToken })).status).toBe(401);
});

test("cinco fallos bloquean esa cuenta con cuenta atrás, y solo esa", async ({ page, browser }) => {
  // Correo exclusivo: el contador es por correo e IP y no afecta a las demás pruebas.
  const correo = `e2e-bloqueo-${randomUUID()}@ryva-burgers.com`;
  await page.goto("/staff/login");
  const alert = page.getByRole("alert");
  for (let attempt = 1; attempt <= 5; attempt++) {
    const answered = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/identity/login");
    await fillLogin(page, correo, newPassword());
    expect((await answered).status()).toBe(401);
    await expect(alert).toHaveText("Correo o contraseña incorrectos");
  }

  await fillLogin(page, correo, newPassword());
  await expect(alert).toContainText("Demasiados intentos");
  const seconds = async () => Number((await alert.textContent())?.match(/en (\d+) s/)?.[1]);
  const first = await seconds();
  expect(first).toBeGreaterThan(0);
  expect(first).toBeLessThanOrEqual(900);
  await expect.poll(seconds).toBeLessThan(first);
  await expect(page.getByRole("button", { name: "Entrar" })).toBeDisabled();

  const other = await (await browser.newContext()).newPage();
  await loginAs(other, await createStaff("CASHIER"));
  await expect(other).toHaveURL("/staff/pos");
});
