/** Checkout público: método de pago, envío idempotente y recuperación de un envío perdido. */

import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError } from "../api/errors";
import type { PaymentMethod } from "../api/orders";
import { cartTotalCents, formatCents, toOrderItems } from "../cart/cartModel";
import { useCart } from "../cart/useCart";
import {
  clearPendingOrder,
  loadPendingOrder,
  PendingGoneError,
  resumePendingOrder,
  submitOrder,
  type PendingOrder,
  type SubmittedOrder,
} from "../orders/submitOrder";
import { webPending } from "../orders/pendingStore";

const METHODS: { value: PaymentMethod; label: string }[] = [
  { value: "CASH", label: "Efectivo al recoger" },
  { value: "LOCAL_CARD", label: "Tarjeta en el local" },
  { value: "TRANSFER", label: "Transferencia bancaria" },
];

function messageFor(err: unknown): string {
  if (err instanceof PendingGoneError) return err.message;
  if (err instanceof ApiError) {
    if (err.code === "network" || err.status >= 500) {
      return "No pudimos confirmar el envío. Tu pedido no se duplicará: pulsa «Reintentar envío».";
    }
    if (err.code === "invalid_command") return `Revisa tu pedido: ${err.detail}`;
    return err.detail;
  }
  return "No se pudo enviar el pedido.";
}

function articleCount(pending: PendingOrder): string {
  const count = pending.items.reduce((sum, item) => sum + item.cantidad, 0);
  return count === 1 ? "1 artículo" : `${count} artículos`;
}

export function CheckoutPage() {
  const { cart, clear } = useCart();
  const navigate = useNavigate();
  const [method, setMethod] = useState<PaymentMethod>("CASH");
  const [pending, setPending] = useState(loadPendingOrder);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Mientras se envía, el navegador avisa antes de cerrar la pestaña (la clave pendiente queda guardada igualmente).
  useEffect(() => {
    if (!busy) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [busy]);

  // Otra pestaña completó o descartó el envío mostrado: deja de ofrecerlo. Los pendientes NUEVOS de
  // otras pestañas se ignoran a propósito (bloquearían un carrito distinto).
  const pendingKey = pending?.key;
  useEffect(() => {
    if (pendingKey === undefined) return;
    return webPending.onRemoved(pendingKey, () => setPending(loadPendingOrder()));
  }, [pendingKey]);

  /** `own` busca el envío recién intentado: si falla se ofrece ese y no uno más antiguo de otra pestaña. */
  async function run(action: () => Promise<SubmittedOrder>, clearsCart: boolean, own: () => PendingOrder | null) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const { orderId } = await action();
      if (clearsCart) clear();
      setPending(null);
      navigate(`/pedido/${orderId}`);
    } catch (err) {
      setPending(own() ?? loadPendingOrder());
      setError(messageFor(err));
      setBusy(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const items = toOrderItems(cart);
    void run(() => submitOrder(items, method), true, () => webPending.findSame(items, method));
  }

  function discardPending(key: string) {
    clearPendingOrder(key);
    setPending(loadPendingOrder());
    setError(null);
  }

  return (
    <main>
      <h1>Confirmar pedido</h1>
      {pending && (
        <section aria-label="Pedido sin confirmar">
          <p>
            Tienes un envío sin confirmar ({articleCount(pending)}, {METHODS.find((m) => m.value === pending.paymentMethod)?.label}).
            Reintentarlo no crea un pedido duplicado.
          </p>
          <button
            type="button"
            disabled={busy}
            // Solo vacía el carrito si lo pendiente es justo lo que hay en él.
            onClick={() =>
              void run(
                () => resumePendingOrder(pending.key),
                JSON.stringify(toOrderItems(cart)) === JSON.stringify(pending.items),
                () => webPending.get(pending.key),
              )
            }
          >
            Reintentar envío
          </button>{" "}
          <button type="button" disabled={busy} onClick={() => discardPending(pending.key)}>
            Descartar
          </button>
        </section>
      )}

      {cart.lines.length === 0 ? (
        !pending && (
          <p>
            Tu carrito está vacío. <Link to="/">Volver al menú</Link>
          </p>
        )
      ) : (
        <form onSubmit={onSubmit}>
          <ul>
            {cart.lines.map((line) => (
              <li key={line.lineId}>
                {line.cantidad} × {line.nombre}
              </li>
            ))}
          </ul>
          <p>Total estimado: ${formatCents(cartTotalCents(cart))}</p>
          <fieldset>
            <legend>Forma de pago</legend>
            {METHODS.map((m) => (
              <label key={m.value}>
                <input
                  type="radio"
                  name="payment"
                  value={m.value}
                  checked={method === m.value}
                  onChange={() => setMethod(m.value)}
                />
                {m.label}
              </label>
            ))}
          </fieldset>
          {method === "TRANSFER" && <p>Tras enviar, verás los datos para transferir y el botón «Ya transferí».</p>}
          <button type="submit" disabled={busy || pending !== null}>
            Confirmar pedido
          </button>
        </form>
      )}
      {error && <p role="alert">{error}</p>}
    </main>
  );
}
