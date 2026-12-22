/**
 * Claves de idempotencia de pedidos aún sin confirmar. Viven en `localStorage` para que sobrevivan
 * al cierre de la pestaña (si no, un envío nuevo usaría otra clave y duplicaría el pedido). Hay una
 * entrada por clave: dos pestañas con carritos distintos nunca se pisan. Caducan: pasado un tiempo
 * ofrecer «Reintentar envío» ya no tiene sentido.
 */

import type { PaymentMethod } from "../api/orders";
import type { OrderItemCreateIn } from "../cart/cartModel";

/** Ranura única de los días 8 (`sessionStorage`) y 9 (`localStorage`): solo se lee para migrarla. */
export const PENDING_ORDER_KEY = "ryva.pendingOrder";
export const PENDING_ORDER_PREFIX = "ryva.pendingOrder.";
export const PENDING_TTL_MS = 24 * 60 * 60 * 1000;
/** Ventas del POS. Solo 2 h: más tarde el reintento mandaría a cocina comida para quien ya se fue. */
export const PENDING_POS_PREFIX = "ryva.pendingPos.";
export const PENDING_POS_TTL_MS = 2 * 60 * 60 * 1000;
/** Margen para relojes que retroceden un poco (NTP); más allá, el valor no es de fiar. */
const CLOCK_SKEW_MS = 60 * 1000;

export type PendingOrder = { key: string; items: OrderItemCreateIn[]; paymentMethod: PaymentMethod };
type StoredOrder = PendingOrder & { createdAt?: unknown };

export type PendingStore = {
  /** Si la clave ya estaba guardada conserva su hora: reintentar no alarga la caducidad. */
  save(pending: PendingOrder, now?: number): void;
  /** El pendiente vigente más antiguo; de paso borra los caducados o corruptos. */
  load(now?: number): PendingOrder | null;
  get(key: string, now?: number): PendingOrder | null;
  findSame(items: OrderItemCreateIn[], paymentMethod: PaymentMethod, now?: number): PendingOrder | null;
  clear(key: string): void;
  /** Avisa si OTRA pestaña quita esa clave (el evento `storage` no llega a la que la borra). Devuelve cómo dejar de oír. */
  onRemoved(key: string, callback: () => void): () => void;
};

/** El envío pendiente ya no está guardado: se completó, se descartó, caducó o el servidor lo rechazó. */
export class PendingGoneError extends Error {
  constructor() {
    super("Ese envío ya no está pendiente (se completó, se descartó o caducó). Compruébalo antes de repetir el pedido.");
  }
}

function parse(raw: string | null): StoredOrder | null {
  if (raw === null) return null;
  try {
    const value = JSON.parse(raw) as Partial<StoredOrder> | null;
    if (value && typeof value.key === "string" && Array.isArray(value.items) && typeof value.paymentMethod === "string") {
      return value as StoredOrder;
    }
  } catch {
    // Valor corrupto: como si no hubiera pendiente.
  }
  return null;
}

function strip({ key, items, paymentMethod }: PendingOrder): PendingOrder {
  return { key, items, paymentMethod };
}

export function createPendingStore(opts: { prefix: string; ttlMs: number; legacyKey?: string }): PendingStore {
  const { prefix, ttlMs, legacyKey } = opts;

  function write(pending: PendingOrder, createdAt: unknown): void {
    localStorage.setItem(prefix + pending.key, JSON.stringify({ ...strip(pending), createdAt }));
  }

  function migrateLegacy(now: number): void {
    if (legacyKey === undefined) return;
    for (const storage of [localStorage, sessionStorage]) {
      const raw = storage.getItem(legacyKey);
      if (raw === null) continue;
      storage.removeItem(legacyKey);
      const legacy = parse(raw);
      if (!legacy || localStorage.getItem(prefix + legacy.key) !== null) continue;
      // El valor del Día 9 trae su hora (y puede haber caducado); el del Día 8 no la tenía.
      write(legacy, storage === sessionStorage ? now : legacy.createdAt);
    }
  }

  /** Entradas vigentes, de la más antigua a la más nueva. */
  function entries(now: number): PendingOrder[] {
    migrateLegacy(now);
    const names = Array.from({ length: localStorage.length }, (_, i) => localStorage.key(i));
    const found: { pending: PendingOrder; createdAt: number }[] = [];
    for (const name of names) {
      if (name === null || !name.startsWith(prefix)) continue;
      const stored = parse(localStorage.getItem(name));
      const createdAt = stored?.createdAt;
      if (
        stored &&
        prefix + stored.key === name &&
        typeof createdAt === "number" &&
        createdAt <= now + CLOCK_SKEW_MS &&
        now - createdAt < ttlMs
      ) {
        found.push({ pending: strip(stored), createdAt });
      } else {
        localStorage.removeItem(name);
      }
    }
    return found.sort((a, b) => a.createdAt - b.createdAt).map((entry) => entry.pending);
  }

  return {
    save: (pending, now = Date.now()) =>
      write(pending, parse(localStorage.getItem(prefix + pending.key))?.createdAt ?? now),
    load: (now = Date.now()) => entries(now)[0] ?? null,
    get: (key, now = Date.now()) => entries(now).find((p) => p.key === key) ?? null,
    findSame: (items, paymentMethod, now = Date.now()) => {
      const wanted = JSON.stringify(items);
      return entries(now).find((p) => p.paymentMethod === paymentMethod && JSON.stringify(p.items) === wanted) ?? null;
    },
    clear: (key) => localStorage.removeItem(prefix + key),
    onRemoved: (key, callback) => {
      const listener = (event: StorageEvent) => {
        // `key === null` es un `localStorage.clear()` completo.
        if (event.key === null || (event.key === prefix + key && event.newValue === null)) callback();
      };
      window.addEventListener("storage", listener);
      return () => window.removeEventListener("storage", listener);
    },
  };
}

export const posPending = createPendingStore({ prefix: PENDING_POS_PREFIX, ttlMs: PENDING_POS_TTL_MS });

export const webPending = createPendingStore({
  prefix: PENDING_ORDER_PREFIX,
  ttlMs: PENDING_TTL_MS,
  legacyKey: PENDING_ORDER_KEY,
});
