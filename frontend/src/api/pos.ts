/** Alta de pedidos del POS (personal): clave propia y el mismo reintento idempotente que la web. */

import type { OrderItemCreateIn } from "../cart/cartModel";
import type { StaffOrder } from "./admin";
import type { Fetcher } from "./kitchen";
import type { PaymentMethod } from "./orders";
import { retryTransient, type Sleep } from "./retry";

export type PosDeps = { sleep?: Sleep; newKey?: () => string };

/** CASH/LOCAL_CARD → `ACCEPTED` (cocina); TRANSFER → `PENDING` hasta que el ADMIN confirme. */
export function createPosOrder(
  fetcher: Fetcher,
  items: OrderItemCreateIn[],
  paymentMethod: PaymentMethod,
  deps: PosDeps = {},
): Promise<StaffOrder> {
  const key = (deps.newKey ?? (() => crypto.randomUUID()))();
  const body = { origen: "POS", payment_method: paymentMethod, idempotency_key: key, items };
  return retryTransient(() => fetcher<StaffOrder>("/api/orders/pos", { method: "POST", body }), deps.sleep);
}
