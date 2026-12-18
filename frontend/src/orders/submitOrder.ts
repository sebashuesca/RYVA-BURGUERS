/**
 * Alta idempotente de pedidos web. La clave se guarda ANTES de enviar: si la respuesta se
 * pierde (red caída tras el POST), el reintento —automático o tras recargar— usa la misma
 * clave y el servidor devuelve el mismo pedido con un token nuevo, sin duplicarlo.
 */

import { ApiError } from "../api/errors";
import { createOrder, type PaymentMethod } from "../api/orders";
import { isWorthResuming, retryTransient } from "../api/retry";
import type { OrderItemCreateIn } from "../cart/cartModel";
import { clearPending, loadPending, savePending, type PendingOrder } from "./pendingStore";
import { trackingStore } from "./trackingStore";

export { PENDING_ORDER_KEY, type PendingOrder } from "./pendingStore";
export { RETRY_DELAYS_MS } from "../api/retry";

export type SubmitDeps = {
  create?: typeof createOrder;
  sleep?: (ms: number) => Promise<void>;
  newKey?: () => string;
};

export type SubmittedOrder = { orderId: string; trackingToken: string };

export function loadPendingOrder(): PendingOrder | null {
  return loadPending();
}

export function clearPendingOrder(): void {
  clearPending();
}

async function send(pending: PendingOrder, deps: SubmitDeps): Promise<SubmittedOrder> {
  const create = deps.create ?? createOrder;
  savePending(pending);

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
      clearPendingOrder();
    }
    throw err;
  }
  if (!order.tracking_token) throw new ApiError(500, "unknown", "El servidor no devolvió el token de seguimiento");
  trackingStore.save(order.id, order.tracking_token);
  clearPendingOrder();
  return { orderId: order.id, trackingToken: order.tracking_token };
}

/** Envía el carrito. Si hay una clave pendiente para el mismo carrito y método, la reutiliza. */
export function submitOrder(
  items: OrderItemCreateIn[],
  paymentMethod: PaymentMethod,
  deps: SubmitDeps = {},
): Promise<SubmittedOrder> {
  const previous = loadPendingOrder();
  const same =
    previous !== null &&
    previous.paymentMethod === paymentMethod &&
    JSON.stringify(previous.items) === JSON.stringify(items);
  const key = same ? previous.key : (deps.newKey ?? (() => crypto.randomUUID()))();
  return send({ key, items, paymentMethod }, deps);
}

/** Reintenta el pedido pendiente tal cual quedó guardado (misma clave, mismos items). */
export function resumePendingOrder(deps: SubmitDeps = {}): Promise<SubmittedOrder> {
  const pending = loadPendingOrder();
  if (!pending) return Promise.reject(new Error("No hay pedido pendiente"));
  return send(pending, deps);
}
