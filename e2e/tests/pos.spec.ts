/** POS: una venta cuya respuesta se pierde, y lo que un CASHIER no puede hacer. */

import { expect, test, type Page } from "@playwright/test";
import { call, createStaff, createWebCashOrder, kitchenOrderIds, posOrdersOf, rejectPayment, type Staff } from "../support/api";
import { loseResponses, POS_ORDERS, WEB_ORDERS, type Lost } from "../support/network";
import { addProduct, loginAs, pendingNotice } from "../support/pages";

async function sellAndLose(page: Page, cashier: Staff, cobro: "Efectivo" | "Transferencia"): Promise<Lost[]> {
  await loginAs(page, cashier);
  await addProduct(page, "RYVA Crispy Chicken");
  await page.getByLabel(cobro).check();
  const network = await loseResponses(page, POS_ORDERS);
  await page.getByRole("button", { name: "Enviar pedido" }).click();
  await expect(page.getByRole("alert")).toContainText("No pudimos confirmar el envío", { timeout: 20_000 });
  await network.restore();
  return network.lost;
}

const retry = (page: Page) => pendingNotice(page).getByRole("button", { name: "Reintentar envío" }).click();

test("respuesta perdida, recarga y reintento: una sola venta y un solo ticket", async ({ page }) => {
  const cashier = await createStaff("CASHIER");
  const lost = await sellAndLose(page, cashier, "Efectivo");
  expect(lost.map((l) => l.status)).toEqual([201, 200, 200, 200]);
  expect(new Set(lost.map((l) => l.key)).size).toBe(1);

  await page.reload();
  const response = page.waitForResponse((r) => new URL(r.url()).pathname === POS_ORDERS);
  await retry(page);
  const resent = await response;
  expect(resent.request().postDataJSON().idempotency_key).toBe(lost[0].key);
  expect(resent.status()).toBe(200);
  await expect(page.getByRole("status")).toHaveText("Enviado a cocina");
  await expect(pendingNotice(page)).toHaveCount(0);

  const sales = (await posOrdersOf(cashier)).map((order) => order.id);
  expect(sales).toEqual([lost[0].body.id]);
  expect((await kitchenOrderIds()).filter((id) => id === sales[0])).toHaveLength(1);
});

test("recuperar una venta que el ADMIN rechazó no dice «Enviado a cocina»", async ({ page }) => {
  const cashier = await createStaff("CASHIER");
  const [first] = await sellAndLose(page, cashier, "Transferencia");
  await rejectPayment(first.body.payments[0].id);

  await retry(page);
  await expect(page.getByRole("alert")).toHaveText("Este pedido fue rechazado: no se preparará.");
  await expect(page.getByText("Enviado a cocina")).toHaveCount(0);
  await expect(pendingNotice(page)).toHaveCount(0);
  expect(await kitchenOrderIds()).not.toContain(first.body.id);
});

test("recuperar una venta cancelada tampoco lo dice", async ({ page }) => {
  await sellAndLose(page, await createStaff("CASHIER"), "Efectivo");
  // Ningún endpoint cancela pedidos todavía: la respuesta es la real, con solo el estado cambiado.
  await page.route((url) => url.pathname === POS_ORDERS, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), estado: "CANCELLED" } });
  });

  await retry(page);
  await expect(page.getByRole("alert")).toHaveText("Este pedido fue cancelado: no se preparará.");
  await expect(page.getByText("Enviado a cocina")).toHaveCount(0);
});

test("un CASHIER no puede aceptar pedidos web ni ver la bandeja", async ({ page }) => {
  const cashier = await createStaff("CASHIER");
  const orderId = await createWebCashOrder();

  const accept = await call(`${WEB_ORDERS}/${orderId}/accept`, { method: "POST", token: cashier.token });
  expect(accept.status).toBe(403);
  expect(accept.body.code).toBe("web_order_requires_admin");
  const order = await call(`${WEB_ORDERS}/${orderId}`, { token: cashier.token });
  expect(order.body.estado).toBe("PENDING");
  expect(await kitchenOrderIds()).not.toContain(orderId);

  await loginAs(page, cashier);
  await page.goto("/staff/admin");
  await expect(page).toHaveURL("/staff/pos");
  await expect(page.getByRole("heading", { name: "Bandeja de pedidos" })).toHaveCount(0);
});
