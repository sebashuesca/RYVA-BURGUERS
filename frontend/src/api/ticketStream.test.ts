import { describe, expect, it, vi } from "vitest";
import type { Ticket } from "../kitchen/ticketsModel";
import { openTicketStream, type StreamStatus } from "./ticketStream";

const encoder = new TextEncoder();

/** Respuesta SSE que emite los trozos dados y después cierra (o se queda abierta). */
function sseResponse(chunks: string[], { keepOpen = false } = {}): Response {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const c of chunks) controller.enqueue(encoder.encode(c));
      if (!keepOpen) controller.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

const ticketEvent = (id: string, estado: string) =>
  `event: ticket\ndata: ${JSON.stringify({ order_id: id, origen: "WEB", estado, total: "1.00", tiempo_estimado: null, items: [] })}\n\n`;

function harness(responses: (Response | Error)[]) {
  const controller = new AbortController();
  const fetchImpl = vi.fn(async (_url: string, _init?: RequestInit) => {
    const next = responses.shift();
    if (!next) {
      controller.abort();
      throw new DOMException("aborted", "AbortError");
    }
    if (next instanceof Error) throw next;
    return next;
  });
  const sleep = vi.fn(async (_ms: number) => undefined);
  const tickets: Ticket[] = [];
  const statuses: StreamStatus[] = [];
  const onRevoked = vi.fn();
  const done = openTicketStream({
    token: "tok-k",
    signal: controller.signal,
    fetchImpl,
    sleep,
    random: () => 0.5,
    onTicket: (t) => tickets.push(t),
    onStatus: (s) => statuses.push(s),
    onRevoked,
  });
  return { controller, fetchImpl, sleep, tickets, statuses, onRevoked, done };
}

describe("openTicketStream", () => {
  it("uses fetch with Authorization (no native SSE transport)", async () => {
    const h = harness([sseResponse([": ping\n\n", ticketEvent("o-1", "ACCEPTED")])]);
    await h.done;
    const [url, init] = h.fetchImpl.mock.calls[0];
    expect(url).toBe("/api/kitchen/stream");
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer tok-k");
    expect(new Headers(init?.headers).get("Accept")).toBe("text/event-stream");
    expect(h.tickets.map((t) => t.order_id)).toEqual(["o-1"]);
    // La ausencia del transporte nativo de SSE en src/ la fija __tests__/architecture.test.ts.
  });

  it("reconnects and resyncs", async () => {
    const h = harness([
      sseResponse([ticketEvent("o-1", "ACCEPTED")]),
      new TypeError("Failed to fetch"),
      new Response("caído", { status: 502 }),
      sseResponse([ticketEvent("o-1", "PREPARING")]),
    ]);
    await h.done;
    expect(h.fetchImpl).toHaveBeenCalledTimes(5);
    // "connected" en cada conexión exitosa: la página re-sincroniza con GET /tickets.
    expect(h.statuses.filter((s) => s === "connected")).toHaveLength(2);
    expect(h.statuses).toContain("reconnecting");
    // Backoff ×2 con jitter (random 0.5 → factor 1); tras conectar vuelve a 1 s.
    expect(h.sleep.mock.calls.map((c) => c[0])).toEqual([1000, 2000, 4000, 1000]);
    expect(h.tickets.map((t) => t.estado)).toEqual(["ACCEPTED", "PREPARING"]);
    expect(h.onRevoked).not.toHaveBeenCalled();
  });

  it("backoff is capped at 30 s", async () => {
    const failures = Array.from({ length: 8 }, () => new TypeError("Failed to fetch"));
    const h = harness(failures);
    await h.done;
    expect(Math.max(...h.sleep.mock.calls.map((c) => c[0]))).toBe(30_000);
  });

  it("stops on 401 and on revoked event", async () => {
    const unauthorized = harness([new Response("{}", { status: 401 }), sseResponse([])]);
    await unauthorized.done;
    expect(unauthorized.onRevoked).toHaveBeenCalledTimes(1);
    expect(unauthorized.fetchImpl).toHaveBeenCalledTimes(1);

    const forbidden = harness([new Response("{}", { status: 403 }), sseResponse([])]);
    await forbidden.done;
    expect(forbidden.onRevoked).toHaveBeenCalledTimes(1);
    expect(forbidden.fetchImpl).toHaveBeenCalledTimes(1);

    const revoked = harness([
      sseResponse([ticketEvent("o-1", "ACCEPTED"), "event: revoked\ndata: {}\n\n", ticketEvent("o-2", "ACCEPTED")], {
        keepOpen: true,
      }),
      sseResponse([]),
    ]);
    await revoked.done;
    expect(revoked.onRevoked).toHaveBeenCalledTimes(1);
    expect(revoked.fetchImpl).toHaveBeenCalledTimes(1);
    expect(revoked.tickets.map((t) => t.order_id)).toEqual(["o-1"]);
  });

  it("abort ends the loop without reconnecting", async () => {
    const h = harness([sseResponse([], { keepOpen: true })]);
    await vi.waitFor(() => expect(h.statuses).toContain("connected"));
    h.controller.abort();
    await h.done;
    expect(h.fetchImpl).toHaveBeenCalledTimes(1);
    expect(h.sleep).not.toHaveBeenCalled();
  });
});
