/** Cliente HTTP del KDS. Recibe el `authedFetch` de la sesión (401 → logout). */

import type { Ticket, TicketAction } from "../kitchen/ticketsModel";
import type { apiFetch } from "./http";

export type Fetcher = typeof apiFetch;

export function listTickets(fetcher: Fetcher, signal?: AbortSignal): Promise<Ticket[]> {
  return fetcher<Ticket[]>("/api/kitchen/tickets", { signal });
}

export function advanceTicket(fetcher: Fetcher, orderId: string, action: TicketAction): Promise<Ticket> {
  return fetcher<Ticket>(`/api/kitchen/tickets/${encodeURIComponent(orderId)}/${action}`, { method: "POST" });
}
