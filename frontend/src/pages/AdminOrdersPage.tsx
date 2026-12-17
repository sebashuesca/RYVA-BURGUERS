/** Bandeja del ADMIN: pedidos pendientes, confirmación de transferencias y aceptación de pedidos web. */

import { useCallback, useEffect, useState } from "react";
import { acceptOrder, confirmPayment, listOrders, rejectPayment, type StaffOrder } from "../api/admin";
import { ApiError } from "../api/errors";
import { inboxActions } from "../admin/inboxModel";
import { useAuth } from "../auth/AuthProvider";

const ESTADOS = ["PENDING", "ACCEPTED", "PREPARING", "READY", "DELIVERED", "REJECTED", "CANCELLED"];

export function AdminOrdersPage() {
  const { session, authedFetch } = useAuth();
  const [estado, setEstado] = useState("PENDING");
  const [origen, setOrigen] = useState("");
  const [orders, setOrders] = useState<StaffOrder[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setOrders(await listOrders(authedFetch, { estado, origen: origen || undefined }));
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 401)) setError("No se pudo cargar la bandeja");
    }
  }, [authedFetch, estado, origen]);

  useEffect(() => {
    void load();
  }, [load]);

  async function decide(id: string, action: () => Promise<unknown>) {
    setBusy(id);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "No se pudo completar la acción");
    } finally {
      setBusy(null);
      void load();
    }
  }

  if (!session) return null;

  return (
    <main>
      <h1>Bandeja de pedidos</h1>
      <label>
        Estado{" "}
        <select value={estado} onChange={(e) => setEstado(e.target.value)}>
          {ESTADOS.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </label>{" "}
      <label>
        Origen{" "}
        <select value={origen} onChange={(e) => setOrigen(e.target.value)}>
          <option value="">Todos</option>
          <option value="WEB">WEB</option>
          <option value="POS">POS</option>
        </select>
      </label>
      {error && <p role="alert">{error}</p>}
      {orders === null && <p>Cargando…</p>}
      {orders?.length === 0 && <p>No hay pedidos con este filtro.</p>}
      {orders?.map((order) => {
        const actions = inboxActions(order, session.role);
        const payment = order.payments[0];
        return (
          <article key={order.id}>
            <h2>
              Pedido {order.id} · {order.origen} · {order.estado}
            </h2>
            <p>
              Total ${order.total}
              {payment && ` · ${payment.metodo} (${payment.estado})`}
            </p>
            <ul>
              {order.items.map((item) => (
                <li key={item.id}>
                  {item.cantidad} × {item.nombre_snapshot}
                </li>
              ))}
            </ul>
            {actions.paymentDecision && (
              <>
                <button
                  type="button"
                  disabled={busy === order.id}
                  onClick={() => void decide(order.id, () => confirmPayment(authedFetch, actions.paymentDecision!))}
                >
                  Confirmar pago
                </button>{" "}
                <button
                  type="button"
                  disabled={busy === order.id}
                  onClick={() => void decide(order.id, () => rejectPayment(authedFetch, actions.paymentDecision!))}
                >
                  Rechazar pago
                </button>
              </>
            )}
            {actions.accept && (
              <button
                type="button"
                disabled={busy === order.id}
                onClick={() => void decide(order.id, () => acceptOrder(authedFetch, order.id))}
              >
                Aceptar
              </button>
            )}
          </article>
        );
      })}
    </main>
  );
}
