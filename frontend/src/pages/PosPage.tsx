/** POS del personal: carrito local, método de pago y alta idempotente. */

import { useEffect, useState } from "react";
import { fetchMenu, type Category } from "../api/catalog";
import { ApiError } from "../api/errors";
import type { PaymentMethod } from "../api/orders";
import { createPosOrder } from "../api/pos";
import { useAuth } from "../auth/AuthProvider";
import { addLine, cartTotalCents, emptyCart, formatCents, removeLine, toOrderItems, type Cart } from "../cart/cartModel";
import { ProductCard } from "./ProductCard";

const METHODS: { value: PaymentMethod; label: string }[] = [
  { value: "CASH", label: "Efectivo" },
  { value: "LOCAL_CARD", label: "Tarjeta" },
  { value: "TRANSFER", label: "Transferencia" },
];

export function PosPage() {
  const { authedFetch } = useAuth();
  const [categories, setCategories] = useState<Category[]>([]);
  const [cart, setCart] = useState<Cart>(emptyCart);
  const [method, setMethod] = useState<PaymentMethod>("CASH");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchMenu(controller.signal)
      .then((menu) => setCategories([...menu].sort((a, b) => a.orden - b.orden)))
      .catch(() => {
        if (!controller.signal.aborted) setError("No se pudo cargar el menú");
      });
    return () => controller.abort();
  }, []);

  async function send() {
    if (busy || cart.lines.length === 0) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const order = await createPosOrder(authedFetch, toOrderItems(cart), method);
      setCart(emptyCart);
      setResult(
        order.estado === "PENDING"
          ? "Esperando confirmación del administrador (transferencia)"
          : "Enviado a cocina",
      );
    } catch (err) {
      setError(err instanceof ApiError && err.code !== "network" ? err.detail : "No se pudo enviar. Reintenta.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main>
      <h1>Punto de venta</h1>
      {categories.map((category) => (
        <section key={category.id}>
          <h2>{category.nombre}</h2>
          {category.products.map((product) => (
            <ProductCard key={product.id} product={product} onAdd={(line) => setCart((c) => addLine(c, line))} />
          ))}
        </section>
      ))}
      <section aria-label="Pedido en curso">
        <h2>Pedido en curso</h2>
        <ul>
          {cart.lines.map((line) => (
            <li key={line.lineId}>
              {line.cantidad} × {line.nombre}{" "}
              <button type="button" onClick={() => setCart((c) => removeLine(c, line.lineId))}>
                Quitar
              </button>
            </li>
          ))}
        </ul>
        <p>Total: ${formatCents(cartTotalCents(cart))}</p>
        <fieldset>
          <legend>Cobro</legend>
          {METHODS.map((m) => (
            <label key={m.value}>
              <input
                type="radio"
                name="pos-payment"
                checked={method === m.value}
                onChange={() => setMethod(m.value)}
              />
              {m.label}
            </label>
          ))}
        </fieldset>
        <button type="button" onClick={() => void send()} disabled={busy || cart.lines.length === 0}>
          Enviar pedido
        </button>
      </section>
      {result && <p role="status">{result}</p>}
      {error && <p role="alert">{error}</p>}
    </main>
  );
}
