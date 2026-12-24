/**
 * Retiene en el navegador los eventos `ticket` del stream del KDS, con la conexión real abierta y los
 * pings y `revoked` pasando. Desde fuera no se puede: cortar el stream provoca una reconexión, que ya
 * vuelve a pedir la cola y taparía lo que se quiere probar.
 */

import type { Page } from "@playwright/test";

type Gate = {
  holding: boolean;
  held: string[];
  deliver(block: string): void;
  indexOf(orderId: string, estado: string): number;
};
declare global {
  interface Window {
    __ticketGate: Gate;
  }
}

export type TicketGate = {
  hold(): Promise<void>;
  /** ¿Está retenido el aviso de ese pedido? El stream trae también los de otras pruebas en paralelo. */
  isHeld(orderId: string, estado: string): Promise<boolean>;
  /** Entrega solo ese aviso; los demás siguen retenidos. Falla si no está. */
  release(orderId: string, estado: string): Promise<void>;
};

/** Hay que llamarla antes de abrir la página. */
export async function holdTickets(page: Page): Promise<TicketGate> {
  await page.addInitScript(() => {
    const gate: Gate = {
      holding: false,
      held: [],
      deliver: () => undefined,
      indexOf: (orderId, estado) =>
        gate.held.findIndex((block) => {
          const event = JSON.parse(block.slice(block.indexOf("data: ") + 6));
          return event.order_id === orderId && event.estado === estado;
        }),
    };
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
    isHeld: (orderId, estado) =>
      page.evaluate(([id, state]) => window.__ticketGate.indexOf(id, state) >= 0, [orderId, estado] as const),
    release: (orderId, estado) =>
      page.evaluate(([id, state]) => {
        const gate = window.__ticketGate;
        const index = gate.indexOf(id, state);
        if (index < 0) throw new Error(`No hay ningún aviso retenido de ${id} en ${state}`);
        gate.deliver(gate.held.splice(index, 1)[0]);
      }, [orderId, estado] as const),
  };
}
