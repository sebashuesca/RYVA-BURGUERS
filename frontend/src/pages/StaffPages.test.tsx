import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../app/AppRoutes";
import { AuthProvider } from "../auth/AuthProvider";
import type { Role } from "../auth/sessionStore";
import { CartProvider } from "../cart/useCart";
import { jsonResponse } from "../test/fetchStubs";
import { seedSession } from "../test/staffHarness";

const menu = [
  {
    id: "c-1",
    nombre: "Hamburguesas",
    orden: 1,
    products: [{ id: "p-1", nombre: "Clásica", precio: "8.50", disponible: true, modifier_groups: [] }],
  },
];

function staffOrder(id: string, origen: string, metodo: string, pago = "PENDING") {
  return {
    id,
    user_id: null,
    origen,
    estado: "PENDING",
    total: "8.50",
    tiempo_estimado: null,
    idempotency_key: `k-${id}`,
    items: [{ id: `i-${id}`, product_id: "p-1", nombre_snapshot: "Clásica", precio_snapshot: "8.50", cantidad: 1, notas: null, modifiers: [] }],
    payments: [{ id: `pay-${id}`, order_id: id, metodo, estado: pago, monto: "8.50", confirmado_por: null, confirmado_en: null }],
  };
}

type Handler = (init?: RequestInit) => Response;

function routeFetch(handlers: Record<string, Handler>) {
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${String(input)}`;
    const handler = handlers[key];
    if (!handler) throw new Error(`fetch inesperado: ${key}`);
    return handler(init);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

function renderApp(path: string, role: Role) {
  seedSession({ role, token: `tok-${role}` });
  return render(
    <MemoryRouter initialEntries={[path]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AuthProvider>
        <CartProvider>
          <AppRoutes />
        </CartProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
}

async function sellOne(method: RegExp) {
  fireEvent.click(await screen.findByRole("button", { name: /añadir/i }));
  fireEvent.click(screen.getByLabelText(method));
  fireEvent.click(screen.getByRole("button", { name: /enviar pedido/i }));
}

describe("StaffNav", () => {
  it("Salir closes the session", async () => {
    routeFetch({ "GET /api/catalog/menu": () => jsonResponse(200, menu) });
    renderApp("/staff/pos", "CASHIER");
    fireEvent.click(await screen.findByRole("button", { name: /salir/i }));
    expect(await screen.findByRole("heading", { name: /acceso del personal/i })).toBeInTheDocument();
    expect(sessionStorage.getItem("ryva.session")).toBeNull();
  });
});

describe("POS", () => {
  it("POS CASH shows sent to kitchen", async () => {
    const fetchMock = routeFetch({
      "GET /api/catalog/menu": () => jsonResponse(200, menu),
      "POST /api/orders/pos": () => jsonResponse(201, { ...staffOrder("o-1", "POS", "CASH"), estado: "ACCEPTED" }),
    });
    renderApp("/staff/pos", "CASHIER");
    await sellOne(/efectivo/i);
    expect(await screen.findByRole("status")).toHaveTextContent("Enviado a cocina");
    const [, init] = fetchMock.mock.calls.find(([url]) => url === "/api/orders/pos")!;
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer tok-CASHIER");
    expect(JSON.parse(String(init?.body))).toMatchObject({ origen: "POS", payment_method: "CASH" });
    // El carrito del POS se vacía tras enviar.
    expect(screen.queryByRole("button", { name: /enviar pedido/i })).toBeDisabled();
  });

  it("POS TRANSFER shows waiting for admin", async () => {
    routeFetch({
      "GET /api/catalog/menu": () => jsonResponse(200, menu),
      "POST /api/orders/pos": () => jsonResponse(201, staffOrder("o-2", "POS", "TRANSFER")),
    });
    renderApp("/staff/pos", "CASHIER");
    await sellOne(/transferencia/i);
    expect(await screen.findByRole("status")).toHaveTextContent("Esperando confirmación del administrador");
  });
});

describe("Bandeja ADMIN", () => {
  it("admin confirms a transfer and accepts a web cash order", async () => {
    const orders = [staffOrder("o-t", "WEB", "TRANSFER", "DECLARED"), staffOrder("o-c", "WEB", "CASH")];
    const fetchMock = routeFetch({
      "GET /api/admin/orders?estado=PENDING": () => jsonResponse(200, orders),
      "POST /api/admin/payments/pay-o-t/confirm": () => jsonResponse(200, {}),
      "POST /api/orders/orders/o-c/accept": () => jsonResponse(200, {}),
    });
    renderApp("/staff/admin", "ADMIN");
    const transfer = (await screen.findByText(/o-t/)).closest("article")!;
    const cash = screen.getByText(/o-c/).closest("article")!;
    expect(within(transfer).queryByRole("button", { name: /aceptar/i })).not.toBeInTheDocument();
    expect(within(transfer).getByRole("button", { name: /rechazar pago/i })).toBeInTheDocument();
    expect(within(cash).queryByRole("button", { name: /confirmar pago/i })).not.toBeInTheDocument();

    fireEvent.click(within(transfer).getByRole("button", { name: /confirmar pago/i }));
    fireEvent.click(within(cash).getByRole("button", { name: /aceptar/i }));
    await vi.waitFor(() => {
      const urls = fetchMock.mock.calls.map(([url, init]) => `${init?.method ?? "GET"} ${String(url)}`);
      expect(urls).toContain("POST /api/admin/payments/pay-o-t/confirm");
      expect(urls).toContain("POST /api/orders/orders/o-c/accept");
    });
  });

  it("cashier cannot open admin inbox", async () => {
    routeFetch({ "GET /api/catalog/menu": () => jsonResponse(200, menu) });
    renderApp("/staff/admin", "CASHIER");
    expect(await screen.findByRole("heading", { name: /punto de venta/i })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /bandeja/i })).not.toBeInTheDocument();
  });

  it("web_order_requires_admin from the server is shown", async () => {
    routeFetch({
      "GET /api/admin/orders?estado=PENDING": () => jsonResponse(200, [staffOrder("o-c", "WEB", "CASH")]),
      "POST /api/orders/orders/o-c/accept": () =>
        jsonResponse(403, { detail: "Solo el administrador acepta pedidos web", code: "web_order_requires_admin" }),
    });
    renderApp("/staff/admin", "ADMIN");
    fireEvent.click(await screen.findByRole("button", { name: /aceptar/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Solo el administrador acepta pedidos web");
  });
});
