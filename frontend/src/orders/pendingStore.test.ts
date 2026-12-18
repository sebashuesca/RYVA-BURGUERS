import { describe, expect, it } from "vitest";
import type { OrderItemCreateIn } from "../cart/cartModel";
import { clearPending, loadPending, PENDING_ORDER_KEY, PENDING_TTL_MS, savePending, type PendingOrder } from "./pendingStore";

const items: OrderItemCreateIn[] = [{ product_id: "p-1", cantidad: 1, modifier_ids: [] }];
const pending: PendingOrder = { key: "clave-pendiente-000001", items, paymentMethod: "CASH" };
const NOW = 1_800_000_000_000;

function stored(): Record<string, unknown> | null {
  const raw = localStorage.getItem(PENDING_ORDER_KEY);
  return raw ? (JSON.parse(raw) as Record<string, unknown>) : null;
}

describe("pendingStore", () => {
  it("pending survives in localStorage (new tab sees it)", () => {
    savePending(pending, NOW);
    sessionStorage.clear(); // otra pestaña: sessionStorage vacío
    expect(loadPending(NOW + 60_000)).toEqual(pending);
    expect(stored()).toMatchObject({ key: pending.key, createdAt: NOW });
  });

  it("expired pending (>24 h) is ignored and removed", () => {
    savePending(pending, NOW);
    expect(loadPending(NOW + PENDING_TTL_MS + 1)).toBeNull();
    expect(stored()).toBeNull();
  });

  it("a pending just under 24 h is still offered", () => {
    savePending(pending, NOW);
    expect(loadPending(NOW + PENDING_TTL_MS - 1)).toEqual(pending);
  });

  it("future or missing createdAt is ignored", () => {
    localStorage.setItem(PENDING_ORDER_KEY, JSON.stringify({ ...pending, createdAt: NOW + 10 * 60_000 }));
    expect(loadPending(NOW)).toBeNull();
    expect(stored()).toBeNull();
    localStorage.setItem(PENDING_ORDER_KEY, JSON.stringify(pending));
    expect(loadPending(NOW)).toBeNull();
    expect(stored()).toBeNull();
  });

  it("legacy sessionStorage value is migrated", () => {
    sessionStorage.setItem(PENDING_ORDER_KEY, JSON.stringify(pending));
    expect(loadPending(NOW)).toEqual(pending);
    expect(sessionStorage.getItem(PENDING_ORDER_KEY)).toBeNull();
    expect(stored()).toMatchObject({ key: pending.key, createdAt: NOW });
  });

  it("corrupt JSON is ignored", () => {
    localStorage.setItem(PENDING_ORDER_KEY, "{no es json");
    sessionStorage.setItem(PENDING_ORDER_KEY, '{"key": 5}');
    expect(loadPending(NOW)).toBeNull();
    expect(stored()).toBeNull();
    expect(sessionStorage.getItem(PENDING_ORDER_KEY)).toBeNull();
  });

  it("clearPending removes it from both storages", () => {
    savePending(pending, NOW);
    sessionStorage.setItem(PENDING_ORDER_KEY, JSON.stringify(pending));
    clearPending();
    expect(stored()).toBeNull();
    expect(sessionStorage.getItem(PENDING_ORDER_KEY)).toBeNull();
  });
});
