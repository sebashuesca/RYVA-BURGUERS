/**
 * Carrito puro (sin React ni DOM). Los importes se suman en centavos enteros; el total es
 * solo orientativo: el servidor recalcula precios y nunca recibe ninguno del cliente.
 */

import type { Modifier, ModifierGroup, Product } from "../api/catalog";

export const MAX_QUANTITY = 100;
export const MAX_NOTES = 500;

export type CartLine = {
  lineId: string;
  productId: string;
  nombre: string;
  unitPrice: string;
  cantidad: number;
  notas?: string;
  modifiers: Modifier[];
};

export type Cart = { lines: CartLine[] };

export type OrderItemCreateIn = {
  product_id: string;
  cantidad: number;
  notas?: string;
  modifier_ids: string[];
};

export const emptyCart: Cart = { lines: [] };

const PRICE = /^(\d+)(?:\.(\d{1,2}))?$/;

export function priceToCents(value: string): number {
  const match = PRICE.exec(value.trim());
  if (!match) throw new Error(`Precio no válido: ${value}`);
  return Number(match[1]) * 100 + Number((match[2] ?? "0").padEnd(2, "0"));
}

export function formatCents(cents: number): string {
  const sign = cents < 0 ? "-" : "";
  const abs = Math.abs(cents);
  return `${sign}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, "0")}`;
}

export function validateSelection(group: ModifierGroup, selectedIds: string[]): string | null {
  const known = new Set(group.modifiers.map((m) => m.id));
  const chosen = selectedIds.filter((id) => known.has(id));
  if (chosen.length !== selectedIds.length) return `${group.nombre}: opción no válida`;
  if (chosen.length < group.minimo) return `${group.nombre}: elige al menos ${group.minimo}`;
  if (chosen.length > group.maximo) return `${group.nombre}: elige como máximo ${group.maximo}`;
  return null;
}

/** Construye una línea validando disponibilidad, cantidad y cada grupo de modificadores. */
export function buildLine(
  product: Product,
  selectedIds: string[],
  cantidad: number,
  notas?: string,
): { line: CartLine } | { error: string } {
  if (!product.disponible) return { error: `${product.nombre} no está disponible` };
  if (!Number.isInteger(cantidad) || cantidad < 1 || cantidad > MAX_QUANTITY) {
    return { error: `La cantidad debe estar entre 1 y ${MAX_QUANTITY}` };
  }
  const trimmed = notas?.trim();
  if (trimmed && trimmed.length > MAX_NOTES) return { error: `Las notas admiten ${MAX_NOTES} caracteres` };

  const modifiers: Modifier[] = [];
  const unique = [...new Set(selectedIds)];
  for (const group of product.modifier_groups) {
    const inGroup = unique.filter((id) => group.modifiers.some((m) => m.id === id));
    const problem = validateSelection(group, inGroup);
    if (problem) return { error: problem };
    modifiers.push(...group.modifiers.filter((m) => inGroup.includes(m.id)));
  }
  if (modifiers.length !== unique.length) return { error: "Hay modificadores que no son de este producto" };

  // Orden de selección del usuario: es el que viaja al servidor.
  const ordered = unique.map((id) => modifiers.find((m) => m.id === id)!);
  return {
    line: {
      lineId: crypto.randomUUID(),
      productId: product.id,
      nombre: product.nombre,
      unitPrice: product.precio,
      cantidad,
      notas: trimmed || undefined,
      modifiers: ordered,
    },
  };
}

function sameChoice(a: CartLine, b: CartLine): boolean {
  const ids = (l: CartLine) => l.modifiers.map((m) => m.id).sort().join(",");
  return a.productId === b.productId && (a.notas ?? "") === (b.notas ?? "") && ids(a) === ids(b);
}

export function addLine(cart: Cart, line: CartLine): Cart {
  const existing = cart.lines.find((l) => sameChoice(l, line));
  if (!existing) return { lines: [...cart.lines, line] };
  const cantidad = Math.min(MAX_QUANTITY, existing.cantidad + line.cantidad);
  return { lines: cart.lines.map((l) => (l === existing ? { ...l, cantidad } : l)) };
}

export function setQuantity(cart: Cart, lineId: string, cantidad: number): Cart {
  if (cantidad < 1) return removeLine(cart, lineId);
  const capped = Math.min(MAX_QUANTITY, Math.floor(cantidad));
  return { lines: cart.lines.map((l) => (l.lineId === lineId ? { ...l, cantidad: capped } : l)) };
}

export function removeLine(cart: Cart, lineId: string): Cart {
  return { lines: cart.lines.filter((l) => l.lineId !== lineId) };
}

export function lineTotalCents(line: CartLine): number {
  const extras = line.modifiers.reduce((sum, m) => sum + priceToCents(m.precio_extra), 0);
  return (priceToCents(line.unitPrice) + extras) * line.cantidad;
}

export function cartTotalCents(cart: Cart): number {
  return cart.lines.reduce((sum, l) => sum + lineTotalCents(l), 0);
}

export function toOrderItems(cart: Cart): OrderItemCreateIn[] {
  return cart.lines.map((l) => ({
    product_id: l.productId,
    cantidad: l.cantidad,
    ...(l.notas ? { notas: l.notas } : {}),
    modifier_ids: l.modifiers.map((m) => m.id),
  }));
}
