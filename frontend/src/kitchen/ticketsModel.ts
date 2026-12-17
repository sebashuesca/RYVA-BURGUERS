/** Cola del KDS (puro): upsert por pedido, salida de la cola y acciones por rol. */

import type { Role } from "../auth/sessionStore";

export type KitchenItem = { nombre: string; cantidad: number; notas: string | null; modificadores: string[] };

export type Ticket = {
  order_id: string;
  origen: string;
  estado: string;
  total: string;
  tiempo_estimado: number | null;
  aceptado_en: string | null;
  items: KitchenItem[];
};

export type TicketAction = "start" | "ready" | "deliver";

/** Estados que se ven en cocina; el resto (PENDING, DELIVERED, CANCELLED, REJECTED) no. */
export const QUEUE_STATES: ReadonlySet<string> = new Set(["ACCEPTED", "PREPARING", "READY"]);

const ACTION_BY_STATE: Record<string, TicketAction> = { ACCEPTED: "start", PREPARING: "ready", READY: "deliver" };

const ROLES_BY_ACTION: Record<TicketAction, readonly Role[]> = {
  start: ["KITCHEN", "ADMIN"],
  ready: ["KITCHEN", "ADMIN"],
  deliver: ["KITCHEN", "ADMIN", "CASHIER"],
};

export function actionsFor(role: Role, estado: string): TicketAction[] {
  const action = ACTION_BY_STATE[estado];
  return action && ROLES_BY_ACTION[action].includes(role) ? [action] : [];
}

function toItem(raw: unknown): KitchenItem | null {
  if (!raw || typeof raw !== "object") return null;
  const i = raw as Record<string, unknown>;
  if (typeof i.nombre !== "string" || typeof i.cantidad !== "number") return null;
  return {
    nombre: i.nombre,
    cantidad: i.cantidad,
    notas: typeof i.notas === "string" ? i.notas : null,
    modificadores: Array.isArray(i.modificadores) ? i.modificadores.filter((m): m is string => typeof m === "string") : [],
  };
}

/** Normaliza un `data:` del stream. Los eventos de Redis no traen `modificadores` ni `aceptado_en`. */
export type TicketEvent = Ticket & { partialItems: boolean };

export function parseTicketEvent(data: string): TicketEvent | null {
  let raw: unknown;
  try {
    raw = JSON.parse(data);
  } catch {
    return null;
  }
  if (!raw || typeof raw !== "object") return null;
  const t = raw as Record<string, unknown>;
  if (typeof t.order_id !== "string" || typeof t.estado !== "string") return null;
  const rawItems = Array.isArray(t.items) ? t.items : [];
  return {
    order_id: t.order_id,
    origen: typeof t.origen === "string" ? t.origen : "",
    estado: t.estado,
    total: typeof t.total === "string" ? t.total : String(t.total ?? ""),
    tiempo_estimado: typeof t.tiempo_estimado === "number" ? t.tiempo_estimado : null,
    aceptado_en: typeof t.aceptado_en === "string" ? t.aceptado_en : null,
    items: rawItems.map(toItem).filter((i): i is KitchenItem => i !== null),
    partialItems: rawItems.some((i) => !i || typeof i !== "object" || !("modificadores" in i)),
  };
}

function strip(ticket: Ticket | TicketEvent): Ticket {
  const { partialItems: _ignored, ...rest } = ticket as TicketEvent;
  return rest;
}

/** Upsert por `order_id`; lo que sale de la cola se quita. Conserva datos que el evento no trae. */
export function applyTicketEvent(tickets: Ticket[], event: Ticket | TicketEvent): Ticket[] {
  const index = tickets.findIndex((t) => t.order_id === event.order_id);
  if (!QUEUE_STATES.has(event.estado)) return index === -1 ? tickets : tickets.filter((_, i) => i !== index);
  if (index === -1) return [...tickets, strip(event)];
  const previous = tickets[index];
  const partial = "partialItems" in event && event.partialItems;
  const merged: Ticket = {
    ...strip(event),
    aceptado_en: event.aceptado_en ?? previous.aceptado_en,
    items: partial ? previous.items : event.items,
  };
  return tickets.map((t, i) => (i === index ? merged : t));
}

/** Tras (re)conectar, la lista del servidor es la verdad: sustituye la cola local. */
export function applySnapshot(_local: Ticket[], snapshot: Ticket[]): Ticket[] {
  return snapshot.reduce<Ticket[]>((acc, t) => applyTicketEvent(acc, t), []);
}
