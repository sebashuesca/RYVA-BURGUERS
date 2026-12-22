import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/errors";
import type { OrderItemCreateIn } from "../cart/cartModel";
import { PENDING_ORDER_PREFIX, PENDING_POS_PREFIX, PENDING_POS_TTL_MS, PendingGoneError, posPending, webPending } from "./pendingStore";
import { resumePosOrder, submitPosOrder } from "./submitPosOrder";

const items: OrderItemCreateIn[] = [{ product_id: "p-1", cantidad: 1, modifier_ids: [] }];
const KEY = "clave-pos-0000000001";
const NOW = 1_800_000_000_000;
const noSleep = async () => undefined;
const deps = { sleep: noSleep, newKey: () => KEY };

const failing = (err: unknown) => vi.fn().mockRejectedValue(err);
const keyOf = (fetcher: ReturnType<typeof vi.fn>, call = 0) => fetcher.mock.calls[call][1].body.idempotency_key as string;

describe("submitPosOrder", () => {
  it("stores the key before sending and removes it on success", async () => {
    let seen: unknown = null;
    const fetcher = vi.fn(async () => {
      seen = posPending.get(KEY);
      return { id: "o-1", estado: "ACCEPTED" };
    });
    await submitPosOrder(fetcher as never, items, "CASH", deps);
    expect(seen).toEqual({ key: KEY, items, paymentMethod: "CASH" });
    expect(posPending.load()).toBeNull();
  });

  it.each([
    ["network", new ApiError(0, "network", "sin red")],
    ["500", new ApiError(500, "unknown", "error")],
    ["408", new ApiError(408, "unknown", "timeout")],
    ["429", new ApiError(429, "too_many_attempts", "espera")],
    // Se responden antes de mirar la idempotencia: no prueban que un intento anterior no creara el pedido.
    ["401", new ApiError(401, "authentication_required", "sesión caducada")],
    ["403", new ApiError(403, "password_change_required", "rota la contraseña")],
    ["2xx body lost", new TypeError("body cut")],
  ])("%s keeps the key", async (_name, err) => {
    await expect(submitPosOrder(failing(err), items, "CASH", deps)).rejects.toBe(err);
    expect(posPending.load()?.key).toBe(KEY);
  });

  it.each([400, 404, 409, 422])("a definitive %i clears the key", async (status) => {
    await expect(submitPosOrder(failing(new ApiError(status, "unknown", "no")), items, "CASH", deps)).rejects.toMatchObject({ status });
    expect(posPending.load()).toBeNull();
  });

  it("resume reuses the stored key, items and payment method", async () => {
    await submitPosOrder(failing(new ApiError(0, "network", "sin red")), items, "TRANSFER", deps).catch(() => undefined);
    const fetcher = vi.fn().mockResolvedValue({ id: "o-1", estado: "PENDING" });
    await expect(resumePosOrder(fetcher, KEY, deps)).resolves.toMatchObject({ estado: "PENDING" });
    expect(fetcher.mock.calls[0][1].body).toEqual({ origen: "POS", payment_method: "TRANSFER", idempotency_key: KEY, items });
    expect(posPending.load()).toBeNull();
  });

  it("a failed resume does not extend the 2 h window", async () => {
    const createdAt = Date.now() - 60 * 60 * 1000;
    posPending.save({ key: KEY, items, paymentMethod: "CASH" }, createdAt);
    await resumePosOrder(failing(new ApiError(0, "network", "sin red")), KEY, deps).catch(() => undefined);
    expect(posPending.get(KEY, createdAt + PENDING_POS_TTL_MS - 1)?.key).toBe(KEY);
    expect(posPending.get(KEY, createdAt + PENDING_POS_TTL_MS)).toBeNull();
  });

  it("keeps the key after an ambiguous failure even if another tab removed it meanwhile", async () => {
    const fetcher = vi.fn(async () => {
      posPending.clear(KEY);
      throw new ApiError(500, "unknown", "error");
    });
    await submitPosOrder(fetcher as never, items, "CASH", deps).catch(() => undefined);
    expect(posPending.load()?.key).toBe(KEY);
  });

  it("resume of a vanished key sends nothing", async () => {
    const fetcher = vi.fn();
    await expect(resumePosOrder(fetcher, KEY, deps)).rejects.toBeInstanceOf(PendingGoneError);
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("two identical sales are two orders (never merged by cart)", async () => {
    await submitPosOrder(failing(new ApiError(0, "network", "sin red")), items, "CASH", deps).catch(() => undefined);
    const fetcher = vi.fn().mockResolvedValue({ id: "o-2", estado: "ACCEPTED" });
    await submitPosOrder(fetcher, items, "CASH", { ...deps, newKey: () => "clave-pos-0000000002" });
    expect(keyOf(fetcher)).toBe("clave-pos-0000000002");
    expect(posPending.load()?.key).toBe(KEY);
  });
});

describe("posPending", () => {
  const pending = { key: KEY, items, paymentMethod: "CASH" as const };

  it("expires after 2 h and the expired entry is removed", () => {
    expect(PENDING_POS_TTL_MS).toBe(2 * 60 * 60 * 1000);
    posPending.save(pending, NOW);
    expect(posPending.load(NOW + PENDING_POS_TTL_MS - 1)).toEqual(pending);
    expect(posPending.load(NOW + PENDING_POS_TTL_MS)).toBeNull();
    expect(localStorage.getItem(PENDING_POS_PREFIX + KEY)).toBeNull();
  });

  it("web and POS pendings do not mix", () => {
    posPending.save(pending, NOW);
    expect(webPending.load(NOW)).toBeNull();
    webPending.save({ ...pending, key: "clave-web-0000000001" }, NOW);
    expect(posPending.load(NOW)).toEqual(pending);
    // La limpieza de caducados de uno no toca al otro.
    expect(posPending.load(NOW + PENDING_POS_TTL_MS)).toBeNull();
    expect(localStorage.getItem(`${PENDING_ORDER_PREFIX}clave-web-0000000001`)).not.toBeNull();
  });
});
