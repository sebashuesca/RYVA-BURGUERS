/** Humo: el gateway sirve el SPA con su CSP y el personal puede entrar. */

import { expect, test } from "@playwright/test";
import { createStaff } from "../support/api";
import { loginAs } from "../support/pages";

test("el gateway sirve el menú sembrado con la CSP", async ({ page }) => {
  const response = await page.goto("/");
  expect(response?.headers()["content-security-policy"]).toBe(
    "default-src 'self'; connect-src 'self'; frame-ancestors 'none'",
  );
  await expect(page.getByRole("heading", { name: "RYVA Clasica", exact: true })).toBeVisible();
});

test("un CASHIER entra y llega al POS", async ({ page }) => {
  await loginAs(page, await createStaff("CASHIER"));
  await expect(page).toHaveURL("/staff/pos");
  await expect(page.getByRole("heading", { name: "Punto de venta" })).toBeVisible();
});
