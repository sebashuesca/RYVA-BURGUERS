/** POS del personal: carrito local, método de pago, alta idempotente y recuperación de un envío perdido. */

import { useEffect, useState } from "react";
import type { StaffOrder } from "../api/admin";
import { fetchMenu, type Category } from "../api/catalog";
import { ApiError } from "../api/errors";
import type { PaymentMethod } from "../api/orders";
import { useAuth } from "../auth/AuthProvider";
import { addLine, cartTotalCents, emptyCart, formatCents, removeLine, toOrderItems, type Cart } from "../cart/cartModel";
import { PendingGoneError, posPending, type PendingOrder } from "../orders/pendingStore";
import { resumePosOrder, submitPosOrder } from "../orders/submitPosOrder";
import { ProductCard } from "./ProductCard";

const METHODS: { value: PaymentMethod; label: string }[] = [
  { value: "CASH", label: "Efectivo" },
  { value: "LOCAL_CARD", label: "Tarjeta" },
  { value: "TRANSFER", label: "Transferencia" },
];

function messageFor(err: unknown): string {
  if (err instanceof PendingGoneError) return err.message;
  if (err instanceof ApiError && err.status >= 400 && err.status < 500) return err.detail;
  return "No pudimos confirmar el envío. Pulsa «Reintentar envío»: no se duplicará.";
}

/** Un envío recuperado puede traer una venta que ya avanzó o que el ADMIN rechazó. */
const REFUSED: Record<string, string> = {
  REJECTED: "Este pedido fue rechazado: no se preparará.",
  CANCELLED: "Este pedido fue cancelado: no se preparará.",
};
const RESULT: Record<string, string> = {
  PENDING: "Esperando confirmación del administrador (transferencia)",
  READY: "Este pedido ya está listo para entregar",
  DELIVERED: "Este pedido ya fue entregado",
};

export function PosPage() {
  const { authedFetch } = useAuth();
  const [categories, setCategories] = useState<Category[]>([]);
  const [cart, setCart] = useState<Cart>(emptyCart);
  const [method, setMethod] = useState<PaymentMethod>("CASH");
  const [pending, setPending] = useState(() => posPending.load());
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

  // Otra pestaña completó o descartó el envío mostrado: deja de ofrecerlo.
  const pendingKey = pending?.key;
  useEffect(() => {
    if (pendingKey === undefined) return;
    return posPending.onRemoved(pendingKey, () => setPending(posPending.load()));
  }, [pendingKey]);

  /** `key` es la del envío intentado: si falla se ofrece ese y no uno más antiguo de otra pestaña. */
  async function run(action: () => Promise<StaffOrder>, clearsCart: boolean, key: string) {
    if (busy) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const order = await action();
      if (order.estado in REFUSED) {
        setError(REFUSED[order.estado]);
        return;
      }
      if (clearsCart) setCart(emptyCart);
      setResult(RESULT[order.estado] ?? "Enviado a cocina");
    } catch (err) {
      setError(messageFor(err));
    } finally {
      setPending(posPending.get(key) ?? posPending.load());
      setBusy(false);
    }
  }

  function sell() {
    const key = crypto.randomUUID();
    void run(() => submitPosOrder(authedFetch, toOrderItems(cart), method, { newKey: () => key }), true, key);
  }

  function resume(order: PendingOrder) {
    // Solo vacía el carrito si lo pendiente es justo lo que hay en él.
    const sameCart = JSON.stringify(toOrderItems(cart)) === JSON.stringify(order.items);
    void run(() => resumePosOrder(authedFetch, order.key), sameCart, order.key);
  }

  function discard(order: PendingOrder) {
    posPending.clear(order.key);
    setPending(posPending.load());
    setError(null);
  }

  const products = categories.flatMap((category) => category.products);

  return (
    <main>
      <h1>Punto de venta</h1>
      {pending && (
        <section aria-label="Pedido sin confirmar">
          <p>
            Hay un envío sin confirmar ({METHODS.find((m) => m.value === pending.paymentMethod)?.label}). Reintentarlo no
            crea un pedido duplicado. Antes de descartarlo, comprueba en Cocina que no haya entrado.
          </p>
          <ul>
            {pending.items.map((item, index) => (
              <li key={index}>
                {item.cantidad} × {products.find((p) => p.id === item.product_id)?.nombre ?? "Producto"}
              </li>
            ))}
          </ul>
          <button type="button" disabled={busy} onClick={() => resume(pending)}>
            Reintentar envío
          </button>{" "}
          <button type="button" disabled={busy} onClick={() => discard(pending)}>
            Descartar
          </button>
        </section>
      )}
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
        <button
          type="button"
          onClick={sell}
          disabled={busy || pending !== null || cart.lines.length === 0}
        >
          Enviar pedido
        </button>
      </section>
      {result && <p role="status">{result}</p>}
      {error && <p role="alert">{error}</p>}
    </main>
  );
}
