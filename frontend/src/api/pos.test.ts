import { describe, expect, it, vi } from "vitest";
import { ApiError } from "./errors";
import { createPosOrder } from "./pos";

const items = [{ product_id: "p-1", cantidad: 1, modifier_ids: [] }];

describe("createPosOrder", () => {
  it("posts to /api/orders/pos and retries transient failures with the same key", async () => {
    const fetcher = vi
      .fn()
      .mockRejectedValueOnce(new ApiError(0, "network", "sin red"))
      .mockResolvedValueOnce({ id: "o-1", estado: "ACCEPTED" });
    const sleep = vi.fn(async (_ms: number) => undefined);
    const order = await createPosOrder(fetcher, items, "CASH", { sleep, newKey: () => "clave-pos-0000000001" });
    expect(order).toEqual({ id: "o-1", estado: "ACCEPTED" });
    expect(fetcher).toHaveBeenCalledTimes(2);
    for (const [path, opts] of fetcher.mock.calls) {
      expect(path).toBe("/api/orders/pos");
      expect(opts).toMatchObject({
        method: "POST",
        body: { origen: "POS", payment_method: "CASH", idempotency_key: "clave-pos-0000000001", items },
      });
    }
    expect(sleep).toHaveBeenCalledWith(1000);
  });

  it("default key is a UUID and 4xx is not retried", async () => {
    const fetcher = vi.fn().mockRejectedValue(new ApiError(403, "forbidden", "no"));
    await expect(createPosOrder(fetcher, items, "TRANSFER")).rejects.toMatchObject({ status: 403 });
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher.mock.calls[0][1].body.idempotency_key).toMatch(/^[0-9a-f-]{36}$/);
  });
});
