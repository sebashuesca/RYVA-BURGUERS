/** KDS: avisos en vivo, resincronización cada 30 s y corte al revocar la sesión. */

import { expect, test, type Browser, type Page } from "@playwright/test";
import { createStaff, deactivate } from "../support/api";
import { holdTickets } from "../support/holdTickets";
import { loginAs, openKds, sellCash, ticket } from "../support/pages";

const STREAM = "/api/kitchen/stream";
const TICKETS = "/api/kitchen/tickets";
/** Una vuelta de resincronización (30 s) y su margen. */
const RESYNC_TIMEOUT = 35_000;

async function openPos(browser: Browser): Promise<Page> {
  const pos = await (await browser.newContext()).newPage();
  await loginAs(pos, await createStaff("CASHIER"));
  return pos;
}

function countRequests(page: Page, path: string): () => number {
  let count = 0;
  page.on("request", (request) => {
    if (new URL(request.url()).pathname === path) count += 1;
  });
  return () => count;
}

test("una venta del POS aparece en cocina en vivo", async ({ page, browser }) => {
  const pos = await openPos(browser);
  await openKds(page, await createStaff("KITCHEN"));
  const queueRequests = countRequests(page, TICKETS);

  const orderId = await sellCash(pos);
  await expect(ticket(page, orderId)).toBeVisible({ timeout: 5_000 });
  await expect(ticket(page, orderId)).toHaveCount(1);
  // Llegó por el stream, no por volver a pedir la cola.
  expect(queueRequests()).toBe(0);
});

test("un aviso perdido se recupera con la resincronización, sin reconectar", async ({ page, browser }) => {
  const pos = await openPos(browser);
  const streamRequests = countRequests(page, STREAM);
  const gate = await holdTickets(page);
  await openKds(page, await createStaff("KITCHEN"));
  await gate.hold();
  const opened = streamRequests();

  const orderId = await sellCash(pos);
  await expect.poll(() => gate.isHeld(orderId, "ACCEPTED")).toBe(true);
  await expect(ticket(page, orderId)).toHaveCount(0);
  await expect(ticket(page, orderId)).toBeVisible({ timeout: RESYNC_TIMEOUT });
  expect(streamRequests()).toBe(opened);
});

test("un aviso atrasado no deja el ticket en un estado viejo", async ({ page, browser }) => {
  test.setTimeout(120_000);
  const pos = await openPos(browser);
  const gate = await holdTickets(page);
  await openKds(page, await createStaff("KITCHEN"));
  await gate.hold();

  const orderId = await sellCash(pos);
  await expect(ticket(page, orderId)).toBeVisible({ timeout: RESYNC_TIMEOUT });
  await ticket(page, orderId).getByRole("button", { name: "Empezar" }).click();
  await expect(ticket(page, orderId)).toContainText("En preparación");

  // Llega ahora el «Nuevo» de la venta. Los eventos no llevan versión, así que hoy se ve hasta la siguiente
  // vuelta; comprobarlo prueba que el aviso viejo se procesó. El ticket acaba de llegar con una vuelta:
  // la próxima está a casi 30 s y no puede taparlo.
  await gate.release(orderId, "ACCEPTED");
  await expect(ticket(page, orderId)).toContainText("Nuevo");
  await expect(ticket(page, orderId)).toContainText("En preparación", { timeout: RESYNC_TIMEOUT });
  await expect(ticket(page, orderId)).toHaveCount(1);
});

test("revocar la sesión corta el stream y saca al usuario", async ({ page }) => {
  const kitchen = await createStaff("KITCHEN");
  await openKds(page, kitchen);

  await deactivate(kitchen);
  // El stack E2E revalida cada 12 s (scripts/e2e_stack.ps1).
  await expect(page).toHaveURL("/staff/login", { timeout: 20_000 });
  expect(await page.evaluate(() => sessionStorage.getItem("ryva.session"))).toBeNull();

  // Ni reconexiones ni peticiones de la cola: 5 s cubren de sobra el primer reintento (1 s).
  const [streams, queues] = [countRequests(page, STREAM), countRequests(page, TICKETS)];
  await page.waitForTimeout(5_000);
  expect([streams(), queues()]).toEqual([0, 0]);
});
