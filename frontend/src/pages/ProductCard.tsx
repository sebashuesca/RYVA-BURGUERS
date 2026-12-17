/** Tarjeta de producto con selección de modificadores validada antes de añadir. */

import { useState } from "react";
import type { Product } from "../api/catalog";
import { buildLine, type CartLine } from "../cart/cartModel";

export function ProductCard({ product, onAdd }: { product: Product; onAdd(line: CartLine): void }) {
  const [selected, setSelected] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  function toggle(id: string) {
    setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  }

  function add() {
    const result = buildLine(product, selected, 1);
    if ("error" in result) {
      setError(result.error);
      return;
    }
    setError(null);
    setSelected([]);
    onAdd(result.line);
  }

  return (
    <article>
      <h3>{product.nombre}</h3>
      <p>${product.precio}</p>
      {!product.disponible && <p>No disponible</p>}
      {product.modifier_groups.map((group) => (
        <fieldset key={group.id} disabled={!product.disponible}>
          <legend>
            {group.nombre} (elige {group.minimo === group.maximo ? group.minimo : `${group.minimo}–${group.maximo}`})
          </legend>
          {group.modifiers.map((m) => (
            <label key={m.id}>
              <input type="checkbox" checked={selected.includes(m.id)} onChange={() => toggle(m.id)} />
              {m.nombre}
              {m.precio_extra !== "0.00" && ` (+$${m.precio_extra})`}
            </label>
          ))}
        </fieldset>
      ))}
      {error && <p role="alert">{error}</p>}
      <button type="button" onClick={add} disabled={!product.disponible}>
        Añadir
      </button>
    </article>
  );
}
