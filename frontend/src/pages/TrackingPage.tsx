/** Seguimiento público de un pedido (`/pedido/:id`) con el token guardado en este navegador. */

import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../api/errors";
import type { PublicOrder } from "../api/orders";
import { useOrderTracking } from "../orders/useOrderTracking";

const STATE_TEXT: Record<string, string> = {
  PENDING: "Esperando confirmación del restaurante",
  ACCEPTED: "Pedido aceptado",
  PREPARING: "En preparación",
  READY: "Listo para recoger",
  DELIVERED: "Entregado",
  REJECTED: "Pedido rechazado por el restaurante",
  CANCELLED: "Pedido cancelado",
};

function TransferBox({ order, onDeclare }: { order: PublicOrder; onDeclare(): Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const transfer = order.payments.find((p) => p.metodo === "TRANSFER");
  if (!transfer) return null;

  async function declare() {
    setBusy(true);
    setError(null);
    try {
      await onDeclare();
    } catch (err) {
      setError(err instanceof ApiError && err.code !== "network" ? err.detail : "No se pudo avisar. Inténtalo de nuevo.");
    } finally {
      setBusy(false);
    }
  }

  if (transfer.estado === "PENDING" && order.estado === "PENDING") {
    return (
      <section aria-label="Transferencia">
        <p>Transfiere ${transfer.monto} y avísanos cuando lo hayas hecho.</p>
        <button type="button" onClick={() => void declare()} disabled={busy}>
          Ya transferí
        </button>
        {error && <p role="alert">{error}</p>}
      </section>
    );
  }
  if (transfer.estado === "DECLARED") return <p>Transferencia en revisión por el administrador</p>;
  return null;
}

export function TrackingPage() {
  const { id = "" } = useParams();
  const { state, offline, declare } = useOrderTracking(id);

  if (state.status === "gone") {
    return (
      <main>
        <h1>Seguimiento</h1>
        <p>Pedido no encontrado o enlace caducado</p>
        <Link to="/">Volver al menú</Link>
      </main>
    );
  }

  return (
    <main>
      <h1>Seguimiento de tu pedido</h1>
      {offline && <p role="status">Sin conexión; reintentando…</p>}
      {state.status === "loading" ? (
        <p>Cargando…</p>
      ) : (
        <>
          <p>{STATE_TEXT[state.order.estado] ?? state.order.estado}</p>
          {state.order.tiempo_estimado !== null && <p>Tiempo estimado: {state.order.tiempo_estimado} min</p>}
          <ul>
            {state.order.items.map((item) => (
              <li key={item.id}>
                {item.cantidad} × {item.nombre_snapshot}
              </li>
            ))}
          </ul>
          <p>Total: ${state.order.total}</p>
          <TransferBox order={state.order} onDeclare={declare} />
        </>
      )}
    </main>
  );
}
