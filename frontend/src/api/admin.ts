/** Bandeja del ADMIN: pedidos, decisiones de pago (Regla P0) y aceptación de pedidos web. */

import type { Fetcher } from "./kitchen";
import type { OrderItem } from "./orders";

export type StaffPayment = {
  id: string;
  order_id: string;
  metodo: string;
  estado: string;
  monto: string;
  confirmado_por: string | null;
  confirmado_en: string | null;
};

export type StaffOrder = {
  id: string;
  user_id: string | null;
  origen: string;
  estado: string;
  total: string;
  tiempo_estimado: number | null;
  idempotency_key?: string;
  items: OrderItem[];
  payments: StaffPayment[];
};

export type OrderFilter = { estado?: string; origen?: string };

export function listOrders(fetcher: Fetcher, filter: OrderFilter = {}, signal?: AbortSignal): Promise<StaffOrder[]> {
  const params = new URLSearchParams();
  if (filter.estado) params.set("estado", filter.estado);
  if (filter.origen) params.set("origen", filter.origen);
  const query = params.toString();
  return fetcher<StaffOrder[]>(`/api/admin/orders${query ? `?${query}` : ""}`, { signal });
}

export function confirmPayment(fetcher: Fetcher, paymentId: string): Promise<StaffPayment> {
  return fetcher<StaffPayment>(`/api/admin/payments/${encodeURIComponent(paymentId)}/confirm`, { method: "POST" });
}

export function rejectPayment(fetcher: Fetcher, paymentId: string): Promise<StaffPayment> {
  return fetcher<StaffPayment>(`/api/admin/payments/${encodeURIComponent(paymentId)}/reject`, { method: "POST" });
}

export function acceptOrder(fetcher: Fetcher, orderId: string): Promise<StaffOrder> {
  return fetcher<StaffOrder>(`/api/orders/orders/${encodeURIComponent(orderId)}/accept`, { method: "POST" });
}
