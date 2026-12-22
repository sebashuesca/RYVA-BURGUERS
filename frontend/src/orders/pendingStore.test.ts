import { describe, expect, it, vi } from "vitest";
import type { OrderItemCreateIn } from "../cart/cartModel";
import { PENDING_ORDER_KEY, PENDING_ORDER_PREFIX, PENDING_TTL_MS, webPending, type PendingOrder } from "./pendingStore";

const items: OrderItemCreateIn[] = [{ product_id: "p-1", cantidad: 1, modifier_ids: [] }];
const otherItems: OrderItemCreateIn[] = [{ product_id: "p-2", cantidad: 3, modifier_ids: [] }];
const pending: PendingOrder = { key: "clave-pendiente-000001", items, paymentMethod: "CASH" };
const other: PendingOrder = { key: "clave-pendiente-000002", items: otherItems, paymentMethod: "CASH" };
const NOW = 1_800_000_000_000;

function stored(key = pending.key): Record<string, unknown> | null {
  const raw = localStorage.getItem(PENDING_ORDER_PREFIX + key);
  return raw ? (JSON.parse(raw) as Record<string, unknown>) : null;
}

describe("pendingStore", () => {
  it("pending survives in localStorage (new tab sees it)", () => {
    webPending.save(pending, NOW);
    sessionStorage.clear(); // otra pestaña: sessionStorage vacío
    expect(webPending.load(NOW + 60_000)).toEqual(pending);
    expect(stored()).toMatchObject({ key: pending.key, createdAt: NOW });
  });

  it("expired pending (>24 h) is ignored and removed", () => {
    webPending.save(pending, NOW);
    expect(webPending.load(NOW + PENDING_TTL_MS + 1)).toBeNull();
    expect(stored()).toBeNull();
  });

  it("a pending just under 24 h is still offered", () => {
    webPending.save(pending, NOW);
    expect(webPending.load(NOW + PENDING_TTL_MS - 1)).toEqual(pending);
  });

  it("future or missing createdAt is ignored", () => {
    localStorage.setItem(PENDING_ORDER_PREFIX + pending.key, JSON.stringify({ ...pending, createdAt: NOW + 10 * 60_000 }));
    expect(webPending.load(NOW)).toBeNull();
    expect(stored()).toBeNull();
    localStorage.setItem(PENDING_ORDER_PREFIX + pending.key, JSON.stringify(pending));
    expect(webPending.load(NOW)).toBeNull();
    expect(stored()).toBeNull();
  });

  it("two tabs with different carts keep both keys", () => {
    webPending.save(pending, NOW);
    webPending.save(other, NOW + 1);
    webPending.clear(other.key);
    expect(webPending.get(pending.key, NOW + 2)).toEqual(pending);
    expect(webPending.get(other.key, NOW + 2)).toBeNull();
  });

  it("load returns the oldest and drops only expired entries", () => {
    webPending.save(other, NOW + 5);
    webPending.save(pending, NOW);
    expect(webPending.load(NOW + 10)).toEqual(pending);
    expect(webPending.load(NOW + PENDING_TTL_MS + 1)).toEqual(other);
    expect(stored(pending.key)).toBeNull();
    expect(stored(other.key)).not.toBeNull();
  });

  it("findSame matches items and payment method", () => {
    webPending.save(pending, NOW);
    webPending.save(other, NOW);
    expect(webPending.findSame(otherItems, "CASH", NOW)).toEqual(other);
    expect(webPending.findSame(otherItems, "TRANSFER", NOW)).toBeNull();
  });

  it("day 9 single-slot value is migrated keeping createdAt", () => {
    localStorage.setItem(PENDING_ORDER_KEY, JSON.stringify({ ...pending, createdAt: NOW }));
    expect(webPending.load(NOW + 1000)).toEqual(pending);
    expect(localStorage.getItem(PENDING_ORDER_KEY)).toBeNull();
    expect(stored()).toMatchObject({ createdAt: NOW });
  });

  it("an expired day 9 value is not revived by the migration", () => {
    localStorage.setItem(PENDING_ORDER_KEY, JSON.stringify({ ...pending, createdAt: NOW }));
    expect(webPending.load(NOW + PENDING_TTL_MS + 1)).toBeNull();
    expect(localStorage.length).toBe(0);
  });

  it("legacy sessionStorage value (day 8) is migrated", () => {
    sessionStorage.setItem(PENDING_ORDER_KEY, JSON.stringify(pending));
    expect(webPending.load(NOW)).toEqual(pending);
    expect(sessionStorage.getItem(PENDING_ORDER_KEY)).toBeNull();
    expect(stored()).toMatchObject({ key: pending.key, createdAt: NOW });
  });

  it("corrupt JSON is ignored", () => {
    localStorage.setItem(PENDING_ORDER_PREFIX + "rota", "{no es json");
    localStorage.setItem(PENDING_ORDER_KEY, "{tampoco");
    sessionStorage.setItem(PENDING_ORDER_KEY, '{"key": 5}');
    expect(webPending.load(NOW)).toBeNull();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.getItem(PENDING_ORDER_KEY)).toBeNull();
  });

  it("onRemoved fires only when that key disappears in another tab", () => {
    const cb = vi.fn();
    const stop = webPending.onRemoved(pending.key, cb);
    const fire = (key: string | null, newValue: string | null) =>
      window.dispatchEvent(new StorageEvent("storage", { key, newValue }));
    fire(PENDING_ORDER_PREFIX + other.key, null);
    fire(PENDING_ORDER_PREFIX + pending.key, "{}");
    expect(cb).not.toHaveBeenCalled();
    fire(PENDING_ORDER_PREFIX + pending.key, null);
    fire(null, null); // localStorage.clear()
    expect(cb).toHaveBeenCalledTimes(2);
    stop();
    fire(PENDING_ORDER_PREFIX + pending.key, null);
    expect(cb).toHaveBeenCalledTimes(2);
  });

  it("clear(key) leaves other localStorage entries untouched", () => {
    localStorage.setItem("ryva.orders", "{}");
    webPending.save(pending, NOW);
    webPending.clear(pending.key);
    expect(stored()).toBeNull();
    expect(localStorage.getItem("ryva.orders")).toBe("{}");
  });
});
