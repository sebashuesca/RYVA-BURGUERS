import { describe, expect, it, vi } from "vitest";
import { ApiError } from "./errors";
import { apiFetch } from "./http";

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

function stubFetch(response: Response | Error | DOMException) {
  const mock = vi.fn(async () => {
    if (!(response instanceof Response)) throw response;
    return response;
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

async function caught(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (err) {
    if (err instanceof ApiError) return err;
    throw err;
  }
  throw new Error("se esperaba un ApiError");
}

describe("apiFetch", () => {
  it("returns parsed JSON on success", async () => {
    stubFetch(jsonResponse(200, { ok: true }));
    await expect(apiFetch<{ ok: boolean }>("/api/catalog/menu")).resolves.toEqual({ ok: true });
  });

  it("parses detail and code", async () => {
    stubFetch(jsonResponse(404, { detail: "Pedido no encontrado", code: "not_found" }));
    const err = await caught(apiFetch("/api/orders/orders/x"));
    expect(err.status).toBe(404);
    expect(err.code).toBe("not_found");
    expect(err.detail).toBe("Pedido no encontrado");
  });

  it("429 exposes retryAfterSeconds from header", async () => {
    stubFetch(jsonResponse(429, { detail: "Demasiados intentos", code: "too_many_attempts" }, { "Retry-After": "120" }));
    const err = await caught(apiFetch("/api/identity/login", { method: "POST", body: {} }));
    expect(err.code).toBe("too_many_attempts");
    expect(err.retryAfterSeconds).toBe(120);
  });

  it("non-JSON error yields code unknown", async () => {
    stubFetch(new Response("<html>Bad Gateway</html>", { status: 502 }));
    const err = await caught(apiFetch("/api/catalog/menu"));
    expect(err.status).toBe(502);
    expect(err.code).toBe("unknown");
  });

  it("422 validation list becomes invalid_command with joined messages", async () => {
    stubFetch(jsonResponse(422, { detail: [{ msg: "campo requerido" }, { msg: "demasiado corto" }] }));
    const err = await caught(apiFetch("/api/orders/orders", { method: "POST", body: {} }));
    expect(err.code).toBe("invalid_command");
    expect(err.detail).toBe("campo requerido; demasiado corto");
  });

  it("sends Authorization and X-Order-Token only when provided", async () => {
    const mock = stubFetch(jsonResponse(200, {}));
    await apiFetch("/api/orders/orders/1");
    let headers = new Headers((mock.mock.calls[0] as unknown as [string, RequestInit])[1].headers);
    expect(headers.has("Authorization")).toBe(false);
    expect(headers.has("X-Order-Token")).toBe(false);

    mock.mockResolvedValueOnce(jsonResponse(200, {}));
    await apiFetch("/api/orders/orders/1", { token: "abc", orderToken: "tok" });
    headers = new Headers((mock.mock.calls[1] as unknown as [string, RequestInit])[1].headers);
    expect(headers.get("Authorization")).toBe("Bearer abc");
    expect(headers.get("X-Order-Token")).toBe("tok");
  });

  it("serializes body as JSON", async () => {
    const mock = stubFetch(jsonResponse(201, {}));
    await apiFetch("/api/orders/orders", { method: "POST", body: { a: 1 } });
    const init = (mock.mock.calls[0] as unknown as [string, RequestInit])[1];
    expect(init.method).toBe("POST");
    expect(init.body).toBe('{"a":1}');
    expect(new Headers(init.headers).get("Content-Type")).toBe("application/json");
  });

  it("network failure yields code network", async () => {
    stubFetch(new TypeError("Failed to fetch"));
    const err = await caught(apiFetch("/api/catalog/menu"));
    expect(err.status).toBe(0);
    expect(err.code).toBe("network");
  });

  it("abort is rethrown, not wrapped", async () => {
    stubFetch(new DOMException("aborted", "AbortError"));
    await expect(apiFetch("/api/catalog/menu")).rejects.toMatchObject({ name: "AbortError" });
  });

  it("401 calls onUnauthorized", async () => {
    stubFetch(jsonResponse(401, { detail: "Token inválido", code: "invalid_credentials" }));
    const onUnauthorized = vi.fn();
    await caught(apiFetch("/api/kitchen/tickets", { token: "t", onUnauthorized }));
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("204 resolves undefined", async () => {
    stubFetch(new Response(null, { status: 204 }));
    await expect(apiFetch("/api/x")).resolves.toBeUndefined();
  });
});
