/** Pasos de pantalla que comparten varias pruebas. */

import { expect, type Locator, type Page } from "@playwright/test";
import type { Staff } from "./api";
import { POS_ORDERS } from "./network";

export async function fillLogin(page: Page, correo: string, password: string): Promise<void> {
  await page.getByLabel("Correo").fill(correo);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
}

export async function loginAs(page: Page, staff: Staff): Promise<void> {
  await page.goto("/staff/login");
  await fillLogin(page, staff.correo, staff.password);
  await expect(page).not.toHaveURL("/staff/login");
}

/** Añade un producto desde el menú o el POS. Los modificadores obligatorios los elige quien llama. */
export async function addProduct(page: Page, nombre: string, modificadores: string[] = []): Promise<void> {
  const card = page.getByRole("article").filter({ has: page.getByRole("heading", { name: nombre, exact: true }) });
  for (const modificador of modificadores) await card.getByLabel(modificador).check();
  await card.getByRole("button", { name: "Añadir" }).click();
}

/** Venta en efectivo desde la pantalla del POS, ya abierta. Devuelve el id del pedido. */
export async function sellCash(page: Page): Promise<string> {
  await addProduct(page, "RYVA Crispy Chicken");
  const response = page.waitForResponse((r) => new URL(r.url()).pathname === POS_ORDERS);
  await page.getByRole("button", { name: "Enviar pedido" }).click();
  return (await (await response).json()).id;
}

/** Aviso de un envío cuya respuesta se perdió (checkout y POS). */
export function pendingNotice(page: Page): Locator {
  return page.getByRole("region", { name: "Pedido sin confirmar" });
}

/** Ticket de un pedido en el KDS. */
export function ticket(page: Page, orderId: string): Locator {
  return page.getByRole("article").filter({ has: page.getByRole("heading", { name: `Pedido ${orderId}` }) });
}

export async function openKds(page: Page, staff: Staff): Promise<void> {
  await loginAs(page, staff);
  await page.goto("/staff/cocina");
  await expect(page.getByRole("status")).toHaveText("En vivo");
}
