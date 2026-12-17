import { describe, expect, it } from "vitest";
import type { ModifierGroup, Product } from "../api/catalog";
import {
  addLine,
  buildLine,
  cartTotalCents,
  emptyCart,
  formatCents,
  priceToCents,
  removeLine,
  setQuantity,
  toOrderItems,
  validateSelection,
  type CartLine,
} from "./cartModel";

const salsas: ModifierGroup = {
  id: "g-salsa",
  nombre: "Salsas",
  minimo: 1,
  maximo: 2,
  modifiers: [
    { id: "m-bbq", nombre: "BBQ", precio_extra: "0.10" },
    { id: "m-mayo", nombre: "Mayo", precio_extra: "0.20" },
    { id: "m-aji", nombre: "Ají", precio_extra: "0.00" },
  ],
};

const burger: Product = { id: "p-1", nombre: "Clásica", precio: "8.50", disponible: true, modifier_groups: [salsas] };
const papas: Product = { id: "p-2", nombre: "Papas", precio: "0.10", disponible: true, modifier_groups: [] };

function line(result: ReturnType<typeof buildLine>): CartLine {
  if ("error" in result) throw new Error(result.error);
  return result.line;
}

describe("cartModel", () => {
  it("min/max validation per group", () => {
    expect(validateSelection(salsas, [])).toMatch(/al menos 1/);
    expect(validateSelection(salsas, ["m-bbq"])).toBeNull();
    expect(validateSelection(salsas, ["m-bbq", "m-mayo"])).toBeNull();
    expect(validateSelection(salsas, ["m-bbq", "m-mayo", "m-aji"])).toMatch(/como máximo 2/);
    expect(validateSelection(salsas, ["m-otro"])).toMatch(/no válida/);
  });

  it("unavailable product cannot be added", () => {
    const agotada = { ...papas, disponible: false };
    expect(buildLine(agotada, [], 1)).toEqual({ error: "Papas no está disponible" });
  });

  it("buildLine rejects a selection that breaks a group rule", () => {
    expect(buildLine(burger, [], 1)).toHaveProperty("error");
    expect(buildLine(burger, ["m-bbq"], 0)).toHaveProperty("error");
    expect(buildLine(burger, ["m-bbq"], 101)).toHaveProperty("error");
  });

  it('total uses integer cents ("0.10"+"0.20" = 30)', () => {
    expect(priceToCents("0.10") + priceToCents("0.20")).toBe(30);
    let cart = addLine(emptyCart, line(buildLine(papas, [], 1)));
    cart = addLine(cart, line(buildLine({ ...papas, id: "p-3", precio: "0.20" }, [], 1)));
    expect(cartTotalCents(cart)).toBe(30);
    expect(formatCents(cartTotalCents(cart))).toBe("0.30");

    const conSalsas = addLine(emptyCart, line(buildLine(burger, ["m-bbq", "m-mayo"], 2)));
    expect(cartTotalCents(conSalsas)).toBe(2 * (850 + 10 + 20));
  });

  it("priceToCents rejects malformed prices", () => {
    expect(priceToCents("8.5")).toBe(850);
    expect(priceToCents("12")).toBe(1200);
    expect(() => priceToCents("1e3")).toThrow();
    expect(() => priceToCents("-1.00")).toThrow();
  });

  it("toOrderItems omits prices", () => {
    const cart = addLine(emptyCart, line(buildLine(burger, ["m-mayo", "m-bbq"], 2, "sin cebolla")));
    expect(toOrderItems(cart)).toEqual([
      { product_id: "p-1", cantidad: 2, notas: "sin cebolla", modifier_ids: ["m-mayo", "m-bbq"] },
    ]);
    expect(JSON.stringify(toOrderItems(cart))).not.toMatch(/precio|8\.50/);
  });

  it("same product and modifiers merge into one line; quantity edits and removal", () => {
    let cart = addLine(emptyCart, line(buildLine(burger, ["m-bbq"], 1)));
    cart = addLine(cart, line(buildLine(burger, ["m-bbq"], 2)));
    expect(cart.lines).toHaveLength(1);
    expect(cart.lines[0].cantidad).toBe(3);
    cart = addLine(cart, line(buildLine(burger, ["m-mayo"], 1)));
    expect(cart.lines).toHaveLength(2);
    const [first, second] = cart.lines;
    cart = setQuantity(cart, first.lineId, 5);
    expect(cart.lines[0].cantidad).toBe(5);
    cart = setQuantity(cart, first.lineId, 0);
    expect(cart.lines.map((l) => l.lineId)).toEqual([second.lineId]);
    expect(removeLine(cart, second.lineId).lines).toEqual([]);
  });
});
