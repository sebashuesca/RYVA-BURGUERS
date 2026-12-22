/** Alta de pedidos del POS (personal), con el mismo reintento idempotente que la web. */

import type { OrderItemCreateIn } from "../cart/cartModel";
import type { StaffOrder } from "./admin";
import type { Fetcher } from "./kitchen";
import type { PaymentMethod } from "./orders";
import { retryTransient, type Sleep } from "./retry";

/** CASH/LOCAL_CARD → `ACCEPTED` (cocina); TRANSFER → `PENDING` hasta que el ADMIN confirme. */
export function createPosOrder(
  fetcher: Fetcher,
  items: OrderItemCreateIn[],
  paymentMethod: PaymentMethod,
  key: string,
  deps: { sleep?: Sleep } = {},
): Promise<StaffOrder> {
  const body = { origen: "POS", payment_method: paymentMethod, idempotency_key: key, items };
  return retryTransient(() => fetcher<StaffOrder>("/api/orders/pos", { method: "POST", body }), deps.sleep);
}
