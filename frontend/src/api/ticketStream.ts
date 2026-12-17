/**
 * Transporte del stream del KDS: `fetch` + `ReadableStream` con `Authorization: Bearer`
 * (el SSE nativo del navegador no admite cabeceras). Reconecta con backoff exponencial
 * y jitter; cada conexión nueva avisa `connected` para que la página re-sincronice.
 */

import { createSseParser } from "../kitchen/sseParser";
import { parseTicketEvent, type TicketEvent } from "../kitchen/ticketsModel";
import { buildHeaders } from "./http";

export type StreamStatus = "connected" | "reconnecting";

export const STREAM_PATH = "/api/kitchen/stream";
export const BACKOFF_START_MS = 1000;
export const BACKOFF_MAX_MS = 30_000;

export type TicketStreamOptions = {
  token: string;
  signal: AbortSignal;
  onTicket(ticket: TicketEvent): void;
  onRevoked(): void;
  onStatus(status: StreamStatus): void;
  fetchImpl?: (url: string, init?: RequestInit) => Promise<Response>;
  sleep?: (ms: number, signal: AbortSignal) => Promise<void>;
  random?: () => number;
};

function abortableSleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const id = setTimeout(done, ms);
    function done() {
      clearTimeout(id);
      signal.removeEventListener("abort", done);
      resolve();
    }
    signal.addEventListener("abort", done);
  });
}

type ReadOutcome = "closed" | "revoked";

async function consume(body: ReadableStream<Uint8Array>, opts: TicketStreamOptions): Promise<ReadOutcome> {
  const reader = body.getReader();
  const cancel = () => void reader.cancel().catch(() => undefined);
  opts.signal.addEventListener("abort", cancel);
  const parser = createSseParser();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return "closed";
      for (const event of parser.push(value)) {
        if (event.event === "revoked") {
          cancel();
          return "revoked";
        }
        if (event.event === "ticket") {
          const ticket = parseTicketEvent(event.data);
          if (ticket) opts.onTicket(ticket);
        }
      }
    }
  } catch {
    return "closed"; // corte de red a mitad del stream: se reconecta
  } finally {
    opts.signal.removeEventListener("abort", cancel);
  }
}

/** Mantiene el stream vivo hasta `signal.abort()` o una revocación. Resuelve al terminar. */
export async function openTicketStream(opts: TicketStreamOptions): Promise<void> {
  const fetchImpl = opts.fetchImpl ?? ((url: string, init?: RequestInit) => fetch(url, init));
  const sleep = opts.sleep ?? abortableSleep;
  const random = opts.random ?? Math.random;
  let delay = BACKOFF_START_MS;

  const backoff = async () => {
    opts.onStatus("reconnecting");
    const jittered = Math.min(BACKOFF_MAX_MS, Math.round(delay * (0.8 + 0.4 * random())));
    await sleep(jittered, opts.signal);
    delay = Math.min(BACKOFF_MAX_MS, delay * 2);
  };

  while (!opts.signal.aborted) {
    let response: Response;
    try {
      const headers = buildHeaders({ token: opts.token });
      headers.set("Accept", "text/event-stream");
      response = await fetchImpl(STREAM_PATH, { headers, signal: opts.signal, cache: "no-store" });
    } catch {
      if (opts.signal.aborted) return;
      await backoff();
      continue;
    }

    if (response.status === 401 || response.status === 403) {
      opts.onRevoked();
      return;
    }
    if (!response.ok || !response.body) {
      await backoff();
      continue;
    }

    delay = BACKOFF_START_MS;
    opts.onStatus("connected");
    const outcome = await consume(response.body, opts);
    if (outcome === "revoked") {
      opts.onRevoked();
      return;
    }
    if (opts.signal.aborted) return;
    await backoff();
  }
}
