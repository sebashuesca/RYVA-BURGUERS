/**
 * Alta idempotente de pedidos web. La clave se guarda ANTES de enviar: si la respuesta se
 * pierde (red caída tras el POST), el reintento —automático o tras recargar— usa la misma
 * clave y el servidor devuelve el mismo pedido con un token nuevo, sin duplicarlo.
 */

import { ApiError } from "../api/errors";
import { createOrder, type PaymentMethod } from "../api/orders";
import { isWorthResuming, retryTransient } from "../api/retry";
import type { OrderItemCreateIn } from "../cart/cartModel";
import { PendingGoneError, webPending, type PendingOrder } from "./pendingStore";
import { trackingStore } from "./trackingStore";

export { PendingGoneError, type PendingOrder } from "./pendingStore";
export { RETRY_DELAYS_MS } from "../api/retry";

export type SubmitDeps = {
  create?: typeof createOrder;
  sleep?: (ms: number) => Promise<void>;
  newKey?: () => string;
};

export type SubmittedOrder = { orderId: string; trackingToken: string };

export function loadPendingOrder(): PendingOrder | null {
  return webPending.load();
}

export function clearPendingOrder(key: string): void {
  webPending.clear(key);
}

async function send(pending: PendingOrder, deps: SubmitDeps): Promise<SubmittedOrder> {
  const create = deps.create ?? createOrder;
  webPending.save(pending);

  let order: Awaited<ReturnType<typeof createOrder>>;
  try {
    order = await retryTransient(
      () =>
        create({
          origen: "WEB",
          payment_method: pending.paymentMethod,
          idempotency_key: pending.key,
          items: pending.items,
        }),
      deps.sleep,
    );
  } catch (err) {
    // Solo un 4xx definitivo de la API (422, 409...) descarta la clave. Cualquier otro fallo
    // (p. ej. un 2xx cuyo cuerpo se cortó) pudo crear el pedido: la clave se conserva.
    if (err instanceof ApiError && err.status >= 400 && err.status < 500 && !isWorthResuming(err)) {
      clearPendingOrder(pending.key);
    } else {
      // Si otra pestaña la quitó entretanto, vuelve a guardarse: sin ella se repetiría con otra clave.
      webPending.save(pending);
    }
    throw err;
  }
  if (!order.tracking_token) throw new ApiError(500, "unknown", "El servidor no devolvió el token de seguimiento");
  trackingStore.save(order.id, order.tracking_token);
  clearPendingOrder(pending.key);
  return { orderId: order.id, trackingToken: order.tracking_token };
}

/** Envía el carrito. Si hay una clave pendiente para el mismo carrito y método, la reutiliza. */
export function submitOrder(
  items: OrderItemCreateIn[],
  paymentMethod: PaymentMethod,
  deps: SubmitDeps = {},
): Promise<SubmittedOrder> {
  const previous = webPending.findSame(items, paymentMethod);
  const key = previous?.key ?? (deps.newKey ?? (() => crypto.randomUUID()))();
  return send({ key, items, paymentMethod }, deps);
}

/** Reintenta el pedido pendiente tal cual quedó guardado (misma clave, mismos items). */
export function resumePendingOrder(key: string, deps: SubmitDeps = {}): Promise<SubmittedOrder> {
  const pending = webPending.get(key);
  if (!pending) return Promise.reject(new PendingGoneError());
  return send(pending, deps);
}
