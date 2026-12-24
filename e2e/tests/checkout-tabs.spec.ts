/** Dos pestañas del mismo cliente en el checkout, con envíos cuya respuesta se pierde. */

import { expect, test, type Page } from "@playwright/test";
import { loseResponses, WEB_ORDERS } from "../support/network";
import { addProduct, pendingNotice } from "../support/pages";

async function openCheckout(page: Page, productos: string[]): Promise<void> {
  await page.goto("/");
  for (const producto of productos) await addProduct(page, producto);
  await page.getByRole("link", { name: "Ir a pagar" }).click();
  await expect(page.getByRole("heading", { name: "Confirmar pedido" })).toBeVisible();
}

async function submitAndLose(page: Page) {
  const network = await loseResponses(page, WEB_ORDERS);
  await page.getByRole("button", { name: "Confirmar pedido" }).click();
  await expect(pendingNotice(page)).toBeVisible({ timeout: 20_000 });
  await network.restore();
  return network.lost;
}

test("completar el envío en una pestaña lo retira de la otra, que conserva su carrito", async ({ context }) => {
  const [a, b] = [await context.newPage(), await context.newPage()];
  await openCheckout(a, ["RYVA Crispy Chicken"]);
  const lost = await submitAndLose(a);

  await b.goto("/");
  await addProduct(b, "RYVA Crispy Chicken");
  await addProduct(b, "RYVA Crispy Chicken");
  await b.getByRole("link", { name: "Ir a pagar" }).click();
  await expect(pendingNotice(b)).toBeVisible();
  await expect(b.getByRole("button", { name: "Confirmar pedido" })).toBeDisabled();

  await pendingNotice(a).getByRole("button", { name: "Reintentar envío" }).click();
  await expect(a).toHaveURL(`/pedido/${lost[0].body.id}`);

  await expect(pendingNotice(b)).toHaveCount(0);
  await expect(b.getByRole("button", { name: "Confirmar pedido" })).toBeEnabled();
  await expect(b.getByText("2 × RYVA Crispy Chicken")).toBeVisible();
});

test("tras un fallo cada pestaña ofrece su propio envío, no el de la otra", async ({ context }) => {
  const [a, b] = [await context.newPage(), await context.newPage()];
  // B abre el checkout antes de que A falle: si no, vería el pendiente de A desde el principio.
  await openCheckout(b, ["RYVA Crispy Chicken", "RYVA Crispy Chicken"]);
  await b.getByLabel("Transferencia bancaria").check();
  await openCheckout(a, ["RYVA Crispy Chicken"]);

  const lostA = await submitAndLose(a);
  const lostB = await submitAndLose(b);
  expect(lostB[0].key).not.toBe(lostA[0].key);

  await expect(pendingNotice(a)).toContainText("1 artículo, Efectivo al recoger");
  await expect(pendingNotice(b)).toContainText("2 artículos, Transferencia bancaria");

  await pendingNotice(b).getByRole("button", { name: "Reintentar envío" }).click();
  await expect(b).toHaveURL(`/pedido/${lostB[0].body.id}`);
  await expect(pendingNotice(a)).toContainText("1 artículo, Efectivo al recoger");
});
