/** Tokens de seguimiento de pedidos públicos en `localStorage` (nunca en la URL). */

export const TRACKING_KEY = "ryva.orders";

type Entries = Record<string, { token: string; savedAt: number }>;

function read(): Entries {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(TRACKING_KEY) ?? "{}");
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? (parsed as Entries) : {};
  } catch {
    return {};
  }
}

function write(entries: Entries): void {
  localStorage.setItem(TRACKING_KEY, JSON.stringify(entries));
}

export const trackingStore = {
  /** Guarda o reemplaza: un reintento idempotente devuelve un token nuevo y mata el anterior. */
  save(orderId: string, token: string): void {
    write({ ...read(), [orderId]: { token, savedAt: Date.now() } });
  },
  get(orderId: string): string | null {
    const entry = read()[orderId];
    return entry && typeof entry.token === "string" ? entry.token : null;
  },
  remove(orderId: string): void {
    const entries = read();
    delete entries[orderId];
    write(entries);
  },
  list(): { orderId: string; token: string }[] {
    return Object.entries(read())
      .sort(([, a], [, b]) => (b.savedAt ?? 0) - (a.savedAt ?? 0))
      .map(([orderId, entry]) => ({ orderId, token: entry.token }));
  },
};
