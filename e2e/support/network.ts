/** Respuestas perdidas: el servidor procesa la petición, pero el navegador solo ve un corte de red. */

import type { Page } from "@playwright/test";

export const WEB_ORDERS = "/api/orders/orders";
export const POS_ORDERS = "/api/orders/pos";

/** Un envío que llegó al servidor. `body` es la respuesta que el navegador nunca recibió. */
export type Lost = { key: string; status: number; body: any };

export async function loseResponses(page: Page, path: string): Promise<{ lost: Lost[]; restore(): Promise<void> }> {
  const lost: Lost[] = [];
  const matches = (url: URL) => url.pathname === path;
  await page.route(matches, async (route) => {
    const response = await route.fetch();
    lost.push({ key: route.request().postDataJSON().idempotency_key, status: response.status(), body: await response.json() });
    await route.abort("connectionreset");
  });
  return { lost, restore: () => page.unroute(matches) };
}
