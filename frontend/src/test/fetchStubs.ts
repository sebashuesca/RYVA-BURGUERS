/** Stubs de `fetch` para tests (no es código de producción). */

import { vi } from "vitest";

export function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

/** Sustituye `fetch` por una cola de respuestas; cada llamada consume la siguiente. */
export function queueFetch(...responses: Response[]) {
  const mock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => {
    const next = responses.shift();
    if (!next) throw new Error("fetch inesperado");
    return next;
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}
