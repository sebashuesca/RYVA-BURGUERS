import { describe, expect, it } from "vitest";
import { actionsFor, applySnapshot, applyTicketEvent, parseTicketEvent, type Ticket } from "./ticketsModel";

function ticket(order_id: string, estado: string, extra: Partial<Ticket> = {}): Ticket {
  return {
    order_id,
    origen: "WEB",
    estado,
    total: "10.00",
    tiempo_estimado: null,
    aceptado_en: null,
    items: [{ nombre: "Clásica", cantidad: 1, notas: null, modificadores: ["BBQ"] }],
    ...extra,
  };
}

describe("ticketsModel", () => {
  it("upserts by order_id without duplicating", () => {
    let tickets = applyTicketEvent([], ticket("o-1", "ACCEPTED"));
    tickets = applyTicketEvent(tickets, ticket("o-1", "PREPARING"));
    tickets = applyTicketEvent(tickets, ticket("o-2", "ACCEPTED"));
    expect(tickets.map((t) => [t.order_id, t.estado])).toEqual([
      ["o-1", "PREPARING"],
      ["o-2", "ACCEPTED"],
    ]);
  });

  it("an event without modificadores keeps the ones already known", () => {
    const base = [ticket("o-1", "ACCEPTED")];
    const event = parseTicketEvent(
      JSON.stringify({ order_id: "o-1", origen: "WEB", estado: "PREPARING", total: "10.00", tiempo_estimado: null, items: [{ nombre: "Clásica", cantidad: 1, notas: null }] }),
    )!;
    const [updated] = applyTicketEvent(base, event);
    expect(updated.estado).toBe("PREPARING");
    expect(updated.items[0].modificadores).toEqual(["BBQ"]);
  });

  it("DELIVERED, CANCELLED and REJECTED leave the queue; PENDING never enters", () => {
    const base = [ticket("o-1", "READY"), ticket("o-2", "ACCEPTED"), ticket("o-3", "ACCEPTED")];
    let tickets = applyTicketEvent(base, ticket("o-1", "DELIVERED"));
    tickets = applyTicketEvent(tickets, ticket("o-2", "CANCELLED"));
    tickets = applyTicketEvent(tickets, ticket("o-3", "REJECTED"));
    expect(tickets).toEqual([]);
    expect(applyTicketEvent([], ticket("o-9", "PENDING"))).toEqual([]);
  });

  it("snapshot after reconnect replaces the queue (no duplicates, drops what left meanwhile)", () => {
    const local = [ticket("o-1", "ACCEPTED"), ticket("o-2", "READY")];
    const snapshot = [ticket("o-1", "PREPARING"), ticket("o-3", "ACCEPTED")];
    expect(applySnapshot(local, snapshot).map((t) => [t.order_id, t.estado])).toEqual([
      ["o-1", "PREPARING"],
      ["o-3", "ACCEPTED"],
    ]);
  });

  it("parseTicketEvent rejects malformed data", () => {
    expect(parseTicketEvent("no-json")).toBeNull();
    expect(parseTicketEvent(JSON.stringify({ estado: "READY" }))).toBeNull();
  });

  it("cashier sees deliver but not start", () => {
    expect(actionsFor("CASHIER", "ACCEPTED")).toEqual([]);
    expect(actionsFor("CASHIER", "PREPARING")).toEqual([]);
    expect(actionsFor("CASHIER", "READY")).toEqual(["deliver"]);
    expect(actionsFor("KITCHEN", "ACCEPTED")).toEqual(["start"]);
    expect(actionsFor("KITCHEN", "PREPARING")).toEqual(["ready"]);
    expect(actionsFor("ADMIN", "READY")).toEqual(["deliver"]);
  });
});
