/** KDS en tiempo real: cola de cocina con stream autenticado y re-sincronización al reconectar. */

import { useCallback, useEffect, useState } from "react";
import { Navigate } from "react-router-dom";
import { ApiError } from "../api/errors";
import { advanceTicket, listTickets } from "../api/kitchen";
import { openTicketStream, type StreamStatus } from "../api/ticketStream";
import { useAuth } from "../auth/AuthProvider";
import { actionsFor, applySnapshot, applyTicketEvent, type Ticket, type TicketAction } from "../kitchen/ticketsModel";

const ACTION_LABEL: Record<TicketAction, string> = { start: "Empezar", ready: "Listo", deliver: "Entregar" };
const STATE_LABEL: Record<string, string> = { ACCEPTED: "Nuevo", PREPARING: "En preparación", READY: "Listo" };

export function KdsPage() {
  const { session, authedFetch, logout } = useAuth();
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [status, setStatus] = useState<StreamStatus | "connecting">("connecting");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const token = session?.token;

  const resync = useCallback(async () => {
    try {
      const snapshot = await listTickets(authedFetch);
      setTickets((local) => applySnapshot(local, snapshot));
      setError(null);
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 401)) setError("No se pudo cargar la cola. Reintentando…");
    }
  }, [authedFetch]);

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    void openTicketStream({
      token,
      signal: controller.signal,
      onTicket: (event) => setTickets((current) => applyTicketEvent(current, event)),
      onRevoked: () => logout(token),
      onStatus: (next) => {
        setStatus(next);
        if (next === "connected") void resync();
      },
    });
    return () => controller.abort();
  }, [token, logout, resync]);

  if (!session) return <Navigate to="/staff/login" replace />;

  async function act(ticket: Ticket, action: TicketAction) {
    setBusy(ticket.order_id);
    try {
      const updated = await advanceTicket(authedFetch, ticket.order_id, action);
      setTickets((current) => applyTicketEvent(current, updated));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "No se pudo actualizar el pedido");
      void resync();
    } finally {
      setBusy(null);
    }
  }

  return (
    <main>
      <h1>Cocina</h1>
      <p role="status">{status === "connected" ? "En vivo" : "Reconectando…"}</p>
      {error && <p role="alert">{error}</p>}
      {tickets.length === 0 && <p>No hay pedidos en cola.</p>}
      {tickets.map((ticket) => (
        <article key={ticket.order_id}>
          <h2>
            Pedido {ticket.order_id} · {ticket.origen} · {STATE_LABEL[ticket.estado] ?? ticket.estado}
          </h2>
          {ticket.tiempo_estimado !== null && <p>{ticket.tiempo_estimado} min</p>}
          <ul>
            {ticket.items.map((item, i) => (
              <li key={i}>
                {item.cantidad} × {item.nombre}
                {item.modificadores.length > 0 && ` (${item.modificadores.join(", ")})`}
                {item.notas && ` — ${item.notas}`}
              </li>
            ))}
          </ul>
          {actionsFor(session.role, ticket.estado).map((action) => (
            <button
              key={action}
              type="button"
              disabled={busy === ticket.order_id}
              onClick={() => void act(ticket, action)}
            >
              {ACTION_LABEL[action]}
            </button>
          ))}
        </article>
      ))}
    </main>
  );
}
