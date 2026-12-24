/** Pedido web por transferencia: respuesta perdida, reintento, declaración y entrada a cocina solo con el ADMIN. */

import { expect, test } from "@playwright/test";
import { adminToken, call, createStaff, kitchenOrderIds, trackingStatus } from "../support/api";
import { loseResponses, WEB_ORDERS } from "../support/network";
import { addProduct, loginAs, openKds, pendingNotice, ticket } from "../support/pages";

test("TRANSFER: se recupera sin duplicarse y solo llega a cocina cuando el ADMIN confirma", async ({ page, browser }) => {
  const kds = await (await browser.newContext()).newPage();
  await openKds(kds, await createStaff("KITCHEN"));

  await page.goto("/");
  await addProduct(page, "RYVA Crispy Chicken");
  await page.getByRole("link", { name: "Ir a pagar" }).click();
  await page.getByLabel("Transferencia bancaria").check();

  // El primer envío y sus tres reintentos automáticos llegan al servidor, pero ninguna respuesta vuelve.
  const network = await loseResponses(page, WEB_ORDERS);
  await page.getByRole("button", { name: "Confirmar pedido" }).click();
  await expect(pendingNotice(page)).toBeVisible({ timeout: 20_000 });
  const { lost } = network;
  expect(lost.map((l) => l.status)).toEqual([201, 200, 200, 200]);
  expect(new Set(lost.map((l) => l.key)).size).toBe(1);
  expect(new Set(lost.map((l) => l.body.id)).size).toBe(1);
  const orderId: string = lost[0].body.id;

  // Tras recargar se ofrece el mismo envío, y reintentarlo lleva al mismo pedido.
  await network.restore();
  await page.reload();
  const resent = page.waitForRequest((request) => new URL(request.url()).pathname === WEB_ORDERS);
  await pendingNotice(page).getByRole("button", { name: "Reintentar envío" }).click();
  expect((await resent).postDataJSON().idempotency_key).toBe(lost[0].key);
  await expect(page).toHaveURL(`/pedido/${orderId}`);

  // Cada reintento reemite el token: los anteriores ya no valen y el guardado sí.
  const token = await page.evaluate((id) => JSON.parse(localStorage.getItem("ryva.orders") ?? "{}")[id]?.token, orderId);
  for (const old of lost) expect(await trackingStatus(orderId, old.body.tracking_token)).toBe(404);
  expect(await trackingStatus(orderId, token)).toBe(200);

  await page.getByRole("button", { name: "Ya transferí" }).click();
  await expect(page.getByText("Transferencia en revisión por el administrador")).toBeVisible();

  // Declarada pero sin confirmar: ni en la cola, ni en pantalla, ni aceptándola a mano.
  const accept = await call(`${WEB_ORDERS}/${orderId}/accept`, { method: "POST", token: adminToken() });
  expect(accept.status).toBe(403);
  expect(accept.body.code).toBe("transfer_requires_admin");
  expect(await kitchenOrderIds()).not.toContain(orderId);
  await expect(ticket(kds, orderId)).toHaveCount(0);

  const inbox = await (await browser.newContext()).newPage();
  await loginAs(inbox, await createStaff("ADMIN"));
  const order = inbox.getByRole("article").filter({ has: inbox.getByRole("heading", { name: `Pedido ${orderId}` }) });
  await order.getByRole("button", { name: "Confirmar pago" }).click();
  await expect(order).toHaveCount(0);

  await expect(ticket(kds, orderId)).toBeVisible();
  await expect(page.getByText("Pedido aceptado")).toBeVisible({ timeout: 15_000 });
});
