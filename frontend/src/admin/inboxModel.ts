/** Qué puede decidir cada rol sobre un pedido de la bandeja (puro; el servidor manda). */

import type { StaffOrder } from "../api/admin";
import type { Role } from "../auth/sessionStore";

export type InboxActions = { accept: boolean; paymentDecision: string | null };

const DIRECT_METHODS: ReadonlySet<string> = new Set(["CASH", "LOCAL_CARD"]);
const UNDECIDED_TRANSFER: ReadonlySet<string> = new Set(["PENDING", "DECLARED"]);

export function inboxActions(order: StaffOrder, role: Role): InboxActions {
  const none: InboxActions = { accept: false, paymentDecision: null };
  if (role !== "ADMIN" || order.estado !== "PENDING") return none;
  const transfer = order.payments.find((p) => p.metodo === "TRANSFER");
  if (transfer) {
    // Regla P0: un TRANSFER solo entra a cocina con la confirmación bancaria; nunca "Aceptar".
    return UNDECIDED_TRANSFER.has(transfer.estado) ? { accept: false, paymentDecision: transfer.id } : none;
  }
  const direct = order.origen === "WEB" && order.payments.some((p) => DIRECT_METHODS.has(p.metodo));
  return { accept: direct, paymentDecision: null };
}
