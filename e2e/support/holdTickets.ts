/**
 * Retiene en el navegador los eventos `ticket` del stream del KDS, con la conexión real abierta y los
 * pings y `revoked` pasando. Desde fuera no se puede: cortar el stream provoca una reconexión, que ya
 * vuelve a pedir la cola y taparía lo que se quiere probar.
 */

import type { Page } from "@playwright/test";

type Gate = { holding: boolean; held: string[]; deliver(block: string): void };
declare global {
  interface Window {
    __ticketGate: Gate;
  }
}

export type TicketGate = {
  hold(): Promise<void>;
  heldCount(): Promise<number>;
  /** Entrega solo el evento retenido más antiguo; los demás siguen retenidos. */
  releaseOldest(): Promise<void>;
};

/** Hay que llamarla antes de abrir la página. */
export async function holdTickets(page: Page): Promise<TicketGate> {
  await page.addInitScript(() => {
    const gate: Gate = { holding: false, held: [], deliver: () => undefined };
    window.__ticketGate = gate;
    const realFetch = window.fetch.bind(window);
    window.fetch = async (input, init) => {
      const response = await realFetch(input, init);
      if (input !== "/api/kitchen/stream" || !response.ok || !response.body) return response;
      const decoder = new TextDecoder();
      const encoder = new TextEncoder();
      let buffer = "";
      const filtered = response.body.pipeThrough(
        new TransformStream<Uint8Array, Uint8Array>({
          start(controller) {
            gate.deliver = (block) => controller.enqueue(encoder.encode(block));
          },
          transform(chunk) {
            buffer += decoder.decode(chunk, { stream: true });
            const blocks = buffer.split("\n\n");
            buffer = blocks.pop() ?? "";
            for (const block of blocks) {
              if (gate.holding && block.startsWith("event: ticket")) gate.held.push(`${block}\n\n`);
              else gate.deliver(`${block}\n\n`);
            }
          },
        }),
      );
      return new Response(filtered, { status: response.status, headers: response.headers });
    };
  });
  return {
    hold: () => page.evaluate(() => void (window.__ticketGate.holding = true)),
    heldCount: () => page.evaluate(() => window.__ticketGate.held.length),
    releaseOldest: () => page.evaluate(() => window.__ticketGate.deliver(window.__ticketGate.held.shift()!)),
  };
}
