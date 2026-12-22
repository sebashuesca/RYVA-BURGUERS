/**
 * Alta idempotente de ventas del POS. La clave se guarda ANTES de enviar: si la respuesta se
 * pierde, «Reintentar envío» usa la misma y cocina no recibe dos comandas de una sola venta.
 * El servidor decide el estado (un TRANSFER sigue `PENDING` hasta que el ADMIN confirme).
 */

import type { StaffOrder } from "../api/admin";
import { ApiError } from "../api/errors";
import type { Fetcher } from "../api/kitchen";
import type { PaymentMethod } from "../api/orders";
import { createPosOrder } from "../api/pos";
import { isWorthResuming, type Sleep } from "../api/retry";
import type { OrderItemCreateIn } from "../cart/cartModel";
import { PendingGoneError, posPending, type PendingOrder } from "./pendingStore";

export type SubmitPosDeps = { sleep?: Sleep; newKey?: () => string };

/**
 * ¿Prueba este error que el pedido no existe? Solo un 4xx definitivo. El 401 y el 403 no: el
 * servidor los responde antes de mirar la clave, y un intento anterior pudo crear el pedido.
 */
function provesNotCreated(err: unknown): boolean {
  if (!(err instanceof ApiError) || err.status < 400 || err.status >= 500) return false;
  return err.status !== 401 && err.status !== 403 && !isWorthResuming(err);
}

async function send(fetcher: Fetcher, pending: PendingOrder, deps: SubmitPosDeps): Promise<StaffOrder> {
  posPending.save(pending);
  try {
    const order = await createPosOrder(fetcher, pending.items, pending.paymentMethod, pending.key, { sleep: deps.sleep });
    posPending.clear(pending.key);
    return order;
  } catch (err) {
    if (provesNotCreated(err)) posPending.clear(pending.key);
    // Si otra pestaña la quitó entretanto, vuelve a guardarse: sin ella se repetiría con otra clave.
    else posPending.save(pending);
    throw err;
  }
}

/**
 * Venta nueva, siempre con clave nueva. A diferencia de la web, un carrito idéntico NO reutiliza
 * la clave pendiente: dos clientes piden lo mismo a menudo y serían dos ventas distintas.
 */
export function submitPosOrder(
  fetcher: Fetcher,
  items: OrderItemCreateIn[],
  paymentMethod: PaymentMethod,
  deps: SubmitPosDeps = {},
): Promise<StaffOrder> {
  const key = (deps.newKey ?? (() => crypto.randomUUID()))();
  return send(fetcher, { key, items, paymentMethod }, deps);
}

/** Reintenta la venta pendiente tal cual quedó guardada (misma clave, artículos y cobro). */
export async function resumePosOrder(fetcher: Fetcher, key: string, deps: SubmitPosDeps = {}): Promise<StaffOrder> {
  const pending = posPending.get(key);
  if (!pending) throw new PendingGoneError();
  return send(fetcher, pending, deps);
}
