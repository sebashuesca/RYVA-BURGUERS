/**
 * Alta idempotente de pedidos web. La clave se guarda ANTES de enviar: si la respuesta se
 * pierde (red caída tras el POST), el reintento —automático o tras recargar— usa la misma
 * clave y el servidor devuelve el mismo pedido con un token nuevo, sin duplicarlo.
 */

import { ApiError } from "../api/errors";
import { createOrder, type PaymentMethod } from "../api/orders";
import type { OrderItemCreateIn } from "../cart/cartModel";
import { trackingStore } from "./trackingStore";

export const PENDING_ORDER_KEY = "ryva.pendingOrder";
export const RETRY_DELAYS_MS = [1000, 2000, 4000] as const;

export type PendingOrder = { key: string; items: OrderItemCreateIn[]; paymentMethod: PaymentMethod };

export type SubmitDeps = {
  create?: typeof createOrder;
  sleep?: (ms: number) => Promise<void>;
  newKey?: () => string;
};

export type SubmittedOrder = { orderId: string; trackingToken: string };

export function loadPendingOrder(): PendingOrder | null {
  try {
    const parsed = JSON.parse(sessionStorage.getItem(PENDING_ORDER_KEY) ?? "null") as PendingOrder | null;
    if (parsed && typeof parsed.key === "string" && Array.isArray(parsed.items) && parsed.paymentMethod) return parsed;
  } catch {
    // Valor corrupto: como si no hubiera pendiente.
  }
  return null;
}

export function clearPendingOrder(): void {
  sessionStorage.removeItem(PENDING_ORDER_KEY);
}

function isRetryable(err: unknown): boolean {
  return err instanceof ApiError && (err.code === "network" || err.status >= 500);
}

const realSleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

async function send(pending: PendingOrder, deps: SubmitDeps): Promise<SubmittedOrder> {
  const create = deps.create ?? createOrder;
  const sleep = deps.sleep ?? realSleep;
  sessionStorage.setItem(PENDING_ORDER_KEY, JSON.stringify(pending));

  for (let attempt = 0; ; attempt++) {
    try {
      const order = await create({
        origen: "WEB",
        payment_method: pending.paymentMethod,
        idempotency_key: pending.key,
        items: pending.items,
      });
      if (!order.tracking_token) throw new ApiError(500, "unknown", "El servidor no devolvió el token de seguimiento");
      trackingStore.save(order.id, order.tracking_token);
      clearPendingOrder();
      return { orderId: order.id, trackingToken: order.tracking_token };
    } catch (err) {
      if (!isRetryable(err) || attempt >= RETRY_DELAYS_MS.length) throw err;
      await sleep(RETRY_DELAYS_MS[attempt]);
    }
  }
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
