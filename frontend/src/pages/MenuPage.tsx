/** Menú público: categorías en su orden, productos con modificadores y resumen del carrito. */

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchMenu, type Category } from "../api/catalog";
import { cartTotalCents, formatCents, lineTotalCents } from "../cart/cartModel";
import { useCart } from "../cart/useCart";
import { ProductCard } from "./ProductCard";

type MenuState = { status: "loading" } | { status: "error" } | { status: "ready"; categories: Category[] };

export function MenuPage() {
  const [menu, setMenu] = useState<MenuState>({ status: "loading" });
  const { cart, add, setQuantity, remove } = useCart();

  useEffect(() => {
    const controller = new AbortController();
    fetchMenu(controller.signal)
      .then((categories) => setMenu({ status: "ready", categories: [...categories].sort((a, b) => a.orden - b.orden) }))
      .catch(() => {
        if (!controller.signal.aborted) setMenu({ status: "error" });
      });
    return () => controller.abort();
  }, []);

  return (
    <main>
      <h1>Menú</h1>
      {menu.status === "loading" && <p>Cargando menú…</p>}
      {menu.status === "error" && <p role="alert">No se pudo cargar el menú. Recarga la página.</p>}
      {menu.status === "ready" &&
        menu.categories.map((category) => (
          <section key={category.id}>
            <h2>{category.nombre}</h2>
            {category.products.map((product) => (
              <ProductCard key={product.id} product={product} onAdd={add} />
            ))}
          </section>
        ))}

      <section aria-label="Tu pedido">
        <h2>Tu pedido</h2>
        {cart.lines.length === 0 ? (
          <p>Aún no has añadido nada.</p>
        ) : (
          <>
            <ul>
              {cart.lines.map((line) => (
                <li key={line.lineId}>
                  {line.nombre}
                  {line.modifiers.length > 0 && ` (${line.modifiers.map((m) => m.nombre).join(", ")})`}
                  {" × "}
                  <input
                    type="number"
                    min={1}
                    max={100}
                    aria-label={`Cantidad de ${line.nombre}`}
                    value={line.cantidad}
                    onChange={(e) => setQuantity(line.lineId, Number(e.target.value))}
                  />{" "}
                  ${formatCents(lineTotalCents(line))}{" "}
                  <button type="button" onClick={() => remove(line.lineId)}>
                    Quitar
                  </button>
                </li>
              ))}
            </ul>
            <p>Total estimado: ${formatCents(cartTotalCents(cart))} (el restaurante confirma el importe final)</p>
            <Link to="/checkout">Ir a pagar</Link>
          </>
        )}
      </section>
    </main>
  );
}
