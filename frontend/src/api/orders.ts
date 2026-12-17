/** Cliente HTTP del servicio orders (flujo público). */

import type { OrderItemCreateIn } from "../cart/cartModel";
import { apiFetch } from "./http";

export type PaymentMethod = "CASH" | "LOCAL_CARD" | "TRANSFER";

export type PublicPayment = { id: string; order_id: string; metodo: string; estado: string; monto: string };

export type OrderItem = {
  id: string;
  product_id: string;
  nombre_snapshot: string;
  precio_snapshot: string;
  cantidad: number;
  notas: string | null;
};

export type PublicOrder = {
  id: string;
  origen: string;
  estado: string;
  total: string;
  tiempo_estimado: number | null;
  items: OrderItem[];
  payments: PublicPayment[];
};

export type OrderCreated = PublicOrder & { tracking_token: string | null };

export type OrderCreateIn = {
  origen: "WEB" | "POS";
  payment_method: PaymentMethod;
  idempotency_key: string;
  items: OrderItemCreateIn[];
};

/** `201` alta nueva; `200` reintento con la misma clave (token de seguimiento nuevo). */
export function createOrder(body: OrderCreateIn, opts: { token?: string } = {}): Promise<OrderCreated> {
  return apiFetch<OrderCreated>("/api/orders/orders", { method: "POST", body, token: opts.token });
}

export function getOrder(orderId: string, orderToken: string, signal?: AbortSignal): Promise<PublicOrder> {
  return apiFetch<PublicOrder>(`/api/orders/orders/${encodeURIComponent(orderId)}`, { orderToken, signal });
}

export function declareTransfer(orderId: string, orderToken: string): Promise<PublicPayment> {
  return apiFetch<PublicPayment>(`/api/orders/orders/${encodeURIComponent(orderId)}/payment/declare`, {
    method: "POST",
    orderToken,
  });
}
