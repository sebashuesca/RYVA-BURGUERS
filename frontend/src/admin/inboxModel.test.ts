import { describe, expect, it } from "vitest";
import type { StaffOrder } from "../api/admin";
import { inboxActions } from "./inboxModel";

function order(origen: string, metodo: string, extra: { estado?: string; pago?: string } = {}): StaffOrder {
  return {
    id: "o-1",
    user_id: null,
    origen,
    estado: extra.estado ?? "PENDING",
    total: "10.00",
    tiempo_estimado: null,
    items: [],
    payments: [
      {
        id: "pay-1",
        order_id: "o-1",
        metodo,
        estado: extra.pago ?? "PENDING",
        monto: "10.00",
        confirmado_por: null,
        confirmado_en: null,
      },
    ],
  };
}

describe("inboxActions", () => {
  it("admin sees confirm/reject on TRANSFER and no accept", () => {
    for (const origen of ["WEB", "POS"]) {
      for (const pago of ["PENDING", "DECLARED"]) {
        expect(inboxActions(order(origen, "TRANSFER", { pago }), "ADMIN")).toEqual({
          accept: false,
          paymentDecision: "pay-1",
        });
      }
    }
  });

  it("accept shown only for WEB CASH/LOCAL_CARD and only to ADMIN", () => {
    expect(inboxActions(order("WEB", "CASH"), "ADMIN")).toEqual({ accept: true, paymentDecision: null });
    expect(inboxActions(order("WEB", "LOCAL_CARD"), "ADMIN")).toEqual({ accept: true, paymentDecision: null });
    expect(inboxActions(order("WEB", "CASH"), "CASHIER")).toEqual({ accept: false, paymentDecision: null });
    expect(inboxActions(order("WEB", "TRANSFER"), "CASHIER")).toEqual({ accept: false, paymentDecision: null });
    expect(inboxActions(order("POS", "CASH"), "ADMIN")).toEqual({ accept: false, paymentDecision: null });
  });

  it("nothing to decide once the order left PENDING or the payment was decided", () => {
    expect(inboxActions(order("WEB", "CASH", { estado: "ACCEPTED" }), "ADMIN")).toEqual({
      accept: false,
      paymentDecision: null,
    });
    expect(inboxActions(order("WEB", "TRANSFER", { pago: "CONFIRMED" }), "ADMIN")).toEqual({
      accept: false,
      paymentDecision: null,
    });
  });
});
