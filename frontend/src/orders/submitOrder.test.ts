import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/errors";
import type { OrderCreated } from "../api/orders";
import type { OrderItemCreateIn } from "../cart/cartModel";
import { PENDING_ORDER_KEY, PENDING_ORDER_PREFIX } from "./pendingStore";
import { clearPendingOrder, loadPendingOrder, PendingGoneError, resumePendingOrder, submitOrder } from "./submitOrder";
import { trackingStore } from "./trackingStore";

const items: OrderItemCreateIn[] = [{ product_id: "p-1", cantidad: 2, modifier_ids: ["m-1"] }];

function created(id: string, token: string): OrderCreated {
  return {
    id,
    origen: "WEB",
    estado: "PENDING",
    total: "17.00",
    tiempo_estimado: null,
    items: [],
    payments: [],
    tracking_token: token,
  };
}

function deps(create: (...args: unknown[]) => Promise<OrderCreated>) {
  const sleep = vi.fn(async (_ms: number) => undefined);
  let n = 0;
  return { create: vi.fn(create), sleep, newKey: () => `key-${++n}-0000000000000000` };
}

describe("submitOrder", () => {
  it("stores the pending key before sending", async () => {
    let seen: unknown = null;
    const d = deps(async () => {
      seen = loadPendingOrder();
      return created("o-1", "t-1");
    });
    await submitOrder(items, "CASH", d);
    expect(seen).toEqual({ key: "key-1-0000000000000000", items, paymentMethod: "CASH" });
    expect(sessionStorage.getItem(PENDING_ORDER_KEY)).toBeNull();
  });

  it("retries with same key after network error", async () => {
    const d = deps(async () => created("o-1", "t-1"));
    d.create
      .mockRejectedValueOnce(new ApiError(0, "network", "sin red"))
      .mockRejectedValueOnce(new ApiError(503, "unknown", "caído"));
    const result = await submitOrder(items, "TRANSFER", d);
    expect(result).toEqual({ orderId: "o-1", trackingToken: "t-1" });
    expect(d.create).toHaveBeenCalledTimes(3);
    const keys = d.create.mock.calls.map((c) => (c[0] as { idempotency_key: string }).idempotency_key);
    expect(new Set(keys)).toEqual(new Set(["key-1-0000000000000000"]));
    expect(d.sleep.mock.calls.map((c) => c[0])).toEqual([1000, 2000]);
    expect(d.create.mock.calls[0][0]).toEqual({
      origen: "WEB",
      payment_method: "TRANSFER",
      idempotency_key: "key-1-0000000000000000",
      items,
    });
  });

  it("gives up after 3 retries and keeps the pending key", async () => {
    const d = deps(async () => {
      throw new ApiError(0, "network", "sin red");
    });
    await expect(submitOrder(items, "CASH", d)).rejects.toMatchObject({ code: "network" });
    expect(d.create).toHaveBeenCalledTimes(4);
    expect(d.sleep.mock.calls.map((c) => c[0])).toEqual([1000, 2000, 4000]);
    expect(loadPendingOrder()?.key).toBe("key-1-0000000000000000");
  });

  it("does not retry a 4xx", async () => {
    const d = deps(async () => {
      throw new ApiError(422, "invalid_command", "producto no disponible");
    });
    await expect(submitOrder(items, "CASH", d)).rejects.toMatchObject({ status: 422 });
    expect(d.create).toHaveBeenCalledTimes(1);
  });

  it("422 clears the pending key", async () => {
    const d = deps(async () => {
      throw new ApiError(422, "invalid_command", "producto no disponible");
    });
    await expect(submitOrder(items, "CASH", d)).rejects.toMatchObject({ status: 422 });
    expect(loadPendingOrder()).toBeNull();
  });

  it("409 clears the pending key", async () => {
    const d = deps(async () => {
      throw new ApiError(409, "conflict", "clave usada con otro pedido");
    });
    await expect(submitOrder(items, "CASH", d)).rejects.toMatchObject({ status: 409 });
    expect(loadPendingOrder()).toBeNull();
  });

  it("429 keeps the pending key", async () => {
    const d = deps(async () => {
      throw new ApiError(429, "too_many_attempts", "espera");
    });
    await expect(submitOrder(items, "CASH", d)).rejects.toMatchObject({ status: 429 });
    expect(loadPendingOrder()?.key).toBe("key-1-0000000000000000");
  });

  it("a non-API failure (2xx body lost mid-read) keeps the pending key", async () => {
    const d = deps(async () => {
      throw new TypeError("body stream already read / connection reset");
    });
    await expect(submitOrder(items, "CASH", d)).rejects.toBeInstanceOf(TypeError);
    expect(loadPendingOrder()?.key).toBe("key-1-0000000000000000");
  });

  it("a 4xx on resume clears the pending key", async () => {
    sessionStorage.setItem(PENDING_ORDER_KEY, JSON.stringify({ key: "pendiente-0000000000", items, paymentMethod: "CASH" }));
    const d = deps(async () => {
      throw new ApiError(422, "invalid_command", "producto no disponible");
    });
    await expect(resumePendingOrder("pendiente-0000000000", d)).rejects.toMatchObject({ status: 422 });
    expect(loadPendingOrder()).toBeNull();
  });

  it("200 retry replaces stored token", async () => {
    trackingStore.save("o-1", "t-old");
    const d = deps(async () => created("o-1", "t-new"));
    await submitOrder(items, "CASH", d);
    expect(trackingStore.get("o-1")).toBe("t-new");
    expect(trackingStore.list()).toEqual([{ orderId: "o-1", token: "t-new" }]);
  });

  it("pending key survives reload and is reused", async () => {
    const first = deps(async () => {
      throw new ApiError(0, "network", "sin red");
    });
    await expect(submitOrder(items, "CASH", first)).rejects.toBeInstanceOf(ApiError);
    expect(localStorage.getItem(PENDING_ORDER_PREFIX + "key-1-0000000000000000")).not.toBeNull();

    // "Recarga" o pestaña nueva: otra instancia de dependencias y sessionStorage vacío; la clave sigue en localStorage.
    sessionStorage.clear();
    const second = deps(async () => created("o-9", "t-9"));
    await resumePendingOrder("key-1-0000000000000000", second);
    expect((second.create.mock.calls[0][0] as { idempotency_key: string }).idempotency_key).toBe(
      "key-1-0000000000000000",
    );
    expect(loadPendingOrder()).toBeNull();

  });

  it("an identical submit while a key is pending reuses that key (double click, duplicated tab)", async () => {
    sessionStorage.setItem(
      PENDING_ORDER_KEY,
      JSON.stringify({ key: "pendiente-0000000000", items, paymentMethod: "CASH" }),
    );
    const d = deps(async () => created("o-9", "t-10"));
    d.newKey = () => "nueva-clave-000000000";
    await submitOrder(items, "CASH", d);
    expect((d.create.mock.calls[0][0] as { idempotency_key: string }).idempotency_key).toBe("pendiente-0000000000");
  });

  it("a different cart gets a new key", async () => {
    const failing = deps(async () => {
      throw new ApiError(0, "network", "sin red");
    });
    await expect(submitOrder(items, "CASH", failing)).rejects.toBeInstanceOf(ApiError);
    const d = deps(async () => created("o-2", "t-2"));
    d.newKey = () => "otra-clave-0000000000";
    await submitOrder([{ ...items[0], cantidad: 3 }], "CASH", d);
    expect((d.create.mock.calls[0][0] as { idempotency_key: string }).idempotency_key).toBe("otra-clave-0000000000");
  });

  it("clearPendingOrder discards the pending key", () => {
    sessionStorage.setItem(PENDING_ORDER_KEY, JSON.stringify({ key: "k", items, paymentMethod: "CASH" }));
    expect(loadPendingOrder()?.key).toBe("k");
    clearPendingOrder("k");
    expect(loadPendingOrder()).toBeNull();
  });

  it("submitOrder with cart A reuses A's key even if B was stored later", async () => {
    const failing = deps(async () => {
      throw new ApiError(0, "network", "sin red");
    });
    const cartB = [{ ...items[0], cantidad: 5 }];
    await expect(submitOrder(items, "CASH", failing)).rejects.toBeInstanceOf(ApiError);
    await expect(submitOrder(cartB, "CASH", failing)).rejects.toBeInstanceOf(ApiError);
    const d = deps(async () => created("o-a", "t-a"));
    d.newKey = () => "nueva-clave-000000000";
    await submitOrder(items, "CASH", d);
    expect((d.create.mock.calls[0][0] as { idempotency_key: string }).idempotency_key).toBe("key-1-0000000000000000");
    // El pendiente de B sigue intacto.
    expect(loadPendingOrder()).toMatchObject({ key: "key-2-0000000000000000", items: cartB });
  });

  it("keeps the key after an ambiguous failure even if another tab removed it meanwhile", async () => {
    const d = deps(async () => {
      clearPendingOrder("key-1-0000000000000000");
      throw new ApiError(500, "unknown", "error");
    });
    await expect(submitOrder(items, "CASH", d)).rejects.toMatchObject({ status: 500 });
    expect(loadPendingOrder()?.key).toBe("key-1-0000000000000000");
  });

  it("resuming a key that no longer exists sends nothing", async () => {
    const d = deps(async () => created("o-1", "t-1"));
    await expect(resumePendingOrder("no-existe-000000000", d)).rejects.toBeInstanceOf(PendingGoneError);
    expect(d.create).not.toHaveBeenCalled();
  });
});
