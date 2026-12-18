/**
 * Clave de idempotencia del pedido web aún sin confirmar. Vive en `localStorage` para que
 * sobreviva al cierre de la pestaña (si no, un envío nuevo usaría otra clave y duplicaría el
 * pedido). Caduca a las 24 h: pasado ese tiempo ofrecer «Reintentar envío» ya no tiene sentido.
 */

import type { PaymentMethod } from "../api/orders";
import type { OrderItemCreateIn } from "../cart/cartModel";

export const PENDING_ORDER_KEY = "ryva.pendingOrder";
export const PENDING_TTL_MS = 24 * 60 * 60 * 1000;
/** Margen para relojes que retroceden un poco (NTP); más allá, el valor no es de fiar. */
const CLOCK_SKEW_MS = 60 * 1000;

export type PendingOrder = { key: string; items: OrderItemCreateIn[]; paymentMethod: PaymentMethod };

function parse(raw: string | null): (PendingOrder & { createdAt?: unknown }) | null {
  if (raw === null) return null;
  try {
    const value = JSON.parse(raw) as Partial<PendingOrder> & { createdAt?: unknown } | null;
    if (value && typeof value.key === "string" && Array.isArray(value.items) && typeof value.paymentMethod === "string") {
      return value as PendingOrder & { createdAt?: unknown };
    }
  } catch {
    // Valor corrupto: como si no hubiera pendiente.
  }
  return null;
}

function strip({ key, items, paymentMethod }: PendingOrder): PendingOrder {
  return { key, items, paymentMethod };
}

export function savePending(pending: PendingOrder, now: number = Date.now()): void {
  localStorage.setItem(PENDING_ORDER_KEY, JSON.stringify({ ...strip(pending), createdAt: now }));
}

export function clearPending(): void {
  localStorage.removeItem(PENDING_ORDER_KEY);
  sessionStorage.removeItem(PENDING_ORDER_KEY);
}

export function loadPending(now: number = Date.now()): PendingOrder | null {
  // Valor del Día 8 en sessionStorage: se adopta con la hora actual y se mueve a localStorage.
  const legacyRaw = sessionStorage.getItem(PENDING_ORDER_KEY);
  if (legacyRaw !== null) {
    sessionStorage.removeItem(PENDING_ORDER_KEY);
    const legacy = parse(legacyRaw);
    if (legacy && localStorage.getItem(PENDING_ORDER_KEY) === null) savePending(legacy, now);
  }

  const raw = localStorage.getItem(PENDING_ORDER_KEY);
  const stored = parse(raw);
  const createdAt = stored?.createdAt;
  const fresh =
    typeof createdAt === "number" && createdAt <= now + CLOCK_SKEW_MS && now - createdAt < PENDING_TTL_MS;
  if (stored && fresh) return strip(stored);
  if (raw !== null) localStorage.removeItem(PENDING_ORDER_KEY);
  return null;
}
