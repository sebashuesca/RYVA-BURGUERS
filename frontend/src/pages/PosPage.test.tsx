import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PENDING_POS_PREFIX } from "../orders/pendingStore";
import { jsonResponse, renderStaff, seedSession } from "../test/staffHarness";
import { PosPage } from "./PosPage";

const menu = [
  {
    id: "c-1",
    nombre: "Hamburguesas",
    orden: 1,
    products: [{ id: "p-1", nombre: "Clásica", precio: "8.50", disponible: true, modifier_groups: [] }],
  },
];
const order = (estado: string) => ({ id: "o-1", user_id: null, origen: "POS", estado, total: "8.50", items: [], payments: [] });

type Reply = () => Response | Promise<Response>;
/** El menú siempre responde; cada POST consume la siguiente respuesta y la última se repite. */
function stubPos(...replies: Reply[]) {
  const bodies: { idempotency_key: string; payment_method: string }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method !== "POST") return jsonResponse(200, menu);
    bodies.push(JSON.parse(String(init.body)));
    return (replies.length > 1 ? replies.shift()! : replies[0])();
  }));
  return bodies;
}
const offline: Reply = () => Promise.reject(new TypeError("sin red"));

function seedPending(key: string, paymentMethod = "CASH", age = 0) {
  const items = [{ product_id: "p-1", cantidad: 1, modifier_ids: [] }];
  localStorage.setItem(PENDING_POS_PREFIX + key, JSON.stringify({ key, items, paymentMethod, createdAt: Date.now() - age }));
}
const button = (name: RegExp) => screen.getByRole("button", { name });
const retryButton = () => screen.queryByRole("button", { name: /reintentar envío/i });

beforeEach(() => void seedSession({ role: "CASHIER" }));
afterEach(() => vi.useRealTimers());

async function sellAndLoseResponse() {
  fireEvent.click(await screen.findByRole("button", { name: /añadir/i }));
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  fireEvent.click(button(/enviar pedido/i));
  await act(async () => vi.advanceTimersByTimeAsync(7100)); // reintentos automáticos: 1 + 2 + 4 s
  vi.useRealTimers();
}

describe("PosPage", () => {
  it("a second attempt after a lost response reuses the same key", async () => {
    const bodies = stubPos(offline, offline, offline, offline, () => jsonResponse(200, order("ACCEPTED")));
    renderStaff("/staff/pos", <PosPage />);
    await sellAndLoseResponse();
    expect(screen.getByRole("alert")).toHaveTextContent("no se duplicará");
    // Con un envío sin confirmar no se puede mandar otro con clave nueva.
    expect(button(/enviar pedido/i)).toBeDisabled();
    fireEvent.click(button(/reintentar envío/i));
    expect(await screen.findByRole("status")).toHaveTextContent("Enviado a cocina");
    expect(bodies).toHaveLength(5);
    expect(new Set(bodies.map((b) => b.idempotency_key)).size).toBe(1);
    expect(retryButton()).toBeNull();
    // El carrito era justo lo pendiente: se vacía.
    expect(button(/enviar pedido/i)).toBeDisabled();
    expect(screen.queryByRole("button", { name: /quitar/i })).toBeNull();
  });

  it("pending POS order is offered after a reload and a resumed TRANSFER still waits for the admin", async () => {
    seedPending("clave-pos-0000000009", "TRANSFER");
    const bodies = stubPos(() => jsonResponse(200, order("PENDING")));
    renderStaff("/staff/pos", <PosPage />);
    expect(await screen.findByText(/1 × Clásica/)).toBeInTheDocument();
    fireEvent.click(button(/reintentar envío/i));
    expect(await screen.findByRole("status")).toHaveTextContent("Esperando confirmación del administrador");
    expect(bodies).toEqual([expect.objectContaining({ idempotency_key: "clave-pos-0000000009", payment_method: "TRANSFER" })]);
  });

  it.each([
    ["REJECTED", "alert", "rechazado"],
    ["CANCELLED", "alert", "cancelado"],
    ["READY", "status", "listo"],
    ["DELIVERED", "status", "entregado"],
  ])("a resumed sale that is already %s is not announced as sent to the kitchen", async (estado, role, text) => {
    seedPending("clave-pos-0000000009", "TRANSFER");
    stubPos(() => jsonResponse(200, order(estado)));
    renderStaff("/staff/pos", <PosPage />);
    fireEvent.click(await screen.findByRole("button", { name: /reintentar envío/i }));
    expect(await screen.findByRole(role)).toHaveTextContent(text);
    expect(screen.queryByText("Enviado a cocina")).toBeNull();
  });

  it("after a lost response it offers this sale, not an older one from another tab", async () => {
    const bodies = stubPos(offline);
    renderStaff("/staff/pos", <PosPage />);
    await screen.findByRole("button", { name: /añadir/i });
    seedPending("clave-otra-pestana-01", "TRANSFER", 60_000);
    await sellAndLoseResponse();
    expect(screen.getByRole("region", { name: "Pedido sin confirmar" })).toHaveTextContent("Efectivo");
    fireEvent.click(button(/reintentar envío/i));
    await vi.waitFor(() => expect(bodies).toHaveLength(5));
    expect(bodies[4].idempotency_key).toBe(bodies[0].idempotency_key);
  });

  it("resuming a different sale keeps the current cart", async () => {
    seedPending("clave-pos-0000000009", "TRANSFER");
    stubPos(() => jsonResponse(200, order("PENDING")));
    renderStaff("/staff/pos", <PosPage />);
    const add = await screen.findByRole("button", { name: /añadir/i });
    fireEvent.click(add);
    fireEvent.click(add);
    fireEvent.click(button(/reintentar envío/i));
    await screen.findByRole("status");
    expect(screen.getAllByRole("button", { name: /quitar/i }).length).toBeGreaterThan(0);
  });

  it("a pending older than 2 h is not offered", async () => {
    seedPending("clave-pos-0000000009", "CASH", 2 * 60 * 60 * 1000);
    stubPos(() => jsonResponse(500, {}));
    renderStaff("/staff/pos", <PosPage />);
    await screen.findByRole("button", { name: /añadir/i });
    expect(retryButton()).toBeNull();
    expect(localStorage.length).toBe(0);
  });

  it("discard removes the pending and allows a new sale", async () => {
    seedPending("clave-pos-0000000009");
    const bodies = stubPos(() => jsonResponse(201, order("ACCEPTED")));
    renderStaff("/staff/pos", <PosPage />);
    fireEvent.click(await screen.findByRole("button", { name: /añadir/i }));
    fireEvent.click(button(/descartar/i));
    expect(retryButton()).toBeNull();
    fireEvent.click(button(/enviar pedido/i));
    expect(await screen.findByRole("status")).toHaveTextContent("Enviado a cocina");
    expect(bodies[0].idempotency_key).not.toBe("clave-pos-0000000009");
  });

  it("a definitive 4xx shows its detail, keeps the cart and leaves nothing to retry", async () => {
    stubPos(() => jsonResponse(422, { detail: "Producto no disponible", code: "invalid_command" }));
    renderStaff("/staff/pos", <PosPage />);
    fireEvent.click(await screen.findByRole("button", { name: /añadir/i }));
    fireEvent.click(button(/enviar pedido/i));
    expect(await screen.findByRole("alert")).toHaveTextContent("Producto no disponible");
    expect(retryButton()).toBeNull();
    expect(button(/enviar pedido/i)).toBeEnabled();
  });

  it("pending resolved in another tab is hidden", async () => {
    seedPending("clave-pos-0000000009");
    stubPos(() => jsonResponse(500, {}));
    renderStaff("/staff/pos", <PosPage />);
    await screen.findByRole("button", { name: /reintentar envío/i });
    const name = `${PENDING_POS_PREFIX}clave-pos-0000000009`;
    localStorage.removeItem(name);
    act(() => void window.dispatchEvent(new StorageEvent("storage", { key: name, newValue: null })));
    expect(retryButton()).toBeNull();
  });
});
