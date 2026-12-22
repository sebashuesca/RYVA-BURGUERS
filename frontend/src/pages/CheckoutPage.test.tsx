import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CART_KEY, CartProvider } from "../cart/useCart";
import { PENDING_ORDER_KEY, PENDING_ORDER_PREFIX } from "../orders/pendingStore";
import { trackingStore } from "../orders/trackingStore";
import { jsonResponse, queueFetch } from "../test/fetchStubs";
import { CheckoutPage } from "./CheckoutPage";

const line = {
  lineId: "l-1",
  productId: "p-1",
  nombre: "Clásica",
  unitPrice: "8.50",
  cantidad: 2,
  modifiers: [],
};

function created(id: string, token: string) {
  return { id, origen: "WEB", estado: "PENDING", total: "17.00", tiempo_estimado: null, items: [], payments: [], tracking_token: token };
}

function renderCheckout() {
  return render(
    <MemoryRouter initialEntries={["/checkout"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <CartProvider>
        <Routes>
          <Route path="/checkout" element={<CheckoutPage />} />
          <Route path="/pedido/:id" element={<p>seguimiento</p>} />
        </Routes>
      </CartProvider>
    </MemoryRouter>,
  );
}

afterEach(() => vi.useRealTimers());

describe("CheckoutPage", () => {
  it("after a lost response it offers this cart, not an older one from another tab", async () => {
    sessionStorage.setItem(CART_KEY, JSON.stringify({ lines: [line] }));
    const fetchMock = vi.fn((_url: RequestInfo | URL, _init?: RequestInit) => Promise.reject(new TypeError("sin red")));
    vi.stubGlobal("fetch", fetchMock);
    renderCheckout();
    const other = { key: "clave-otra-pestana-01", items: [{ product_id: "p-9", cantidad: 1, modifier_ids: [] }], paymentMethod: "CASH" };
    localStorage.setItem(PENDING_ORDER_PREFIX + other.key, JSON.stringify({ ...other, createdAt: Date.now() - 60_000 }));
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    fireEvent.click(screen.getByRole("button", { name: /confirmar pedido/i }));
    await act(async () => vi.advanceTimersByTimeAsync(7100));
    vi.useRealTimers();
    expect(screen.getByRole("region", { name: "Pedido sin confirmar" })).toHaveTextContent("2 artículos");
    fireEvent.click(screen.getByRole("button", { name: /reintentar envío/i }));
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(5));
    const sent = fetchMock.mock.calls.map(([, init]) => JSON.parse(String(init?.body)));
    expect(sent[4]).toEqual(sent[0]);
    expect(sent[4].items[0].product_id).toBe("p-1");
  });

  it("submits the cart with the chosen method, clears it and opens tracking", async () => {
    sessionStorage.setItem(CART_KEY, JSON.stringify({ lines: [line] }));
    const fetchMock = queueFetch(jsonResponse(201, created("o-1", "t-1")));
    renderCheckout();
    fireEvent.click(screen.getByLabelText(/transferencia/i));
    fireEvent.click(screen.getByRole("button", { name: /confirmar pedido/i }));
    expect(await screen.findByText("seguimiento")).toBeInTheDocument();
    const body = JSON.parse(String((fetchMock.mock.calls[0][1] as RequestInit).body));
    expect(body).toMatchObject({ origen: "WEB", payment_method: "TRANSFER", items: [{ product_id: "p-1", cantidad: 2 }] });
    expect(body.idempotency_key).toHaveLength(36);
    expect(trackingStore.get("o-1")).toBe("t-1");
    expect(JSON.parse(sessionStorage.getItem(CART_KEY)!)).toEqual({ lines: [] });
  });

  it("offers to retry a pending order with its same key after a reload", async () => {
    const items = [{ product_id: "p-1", cantidad: 1, modifier_ids: [] }];
    sessionStorage.setItem(PENDING_ORDER_KEY, JSON.stringify({ key: "clave-pendiente-000001", items, paymentMethod: "CASH" }));
    const fetchMock = queueFetch(jsonResponse(200, created("o-7", "t-7")));
    renderCheckout();
    fireEvent.click(screen.getByRole("button", { name: /reintentar envío/i }));
    expect(await screen.findByText("seguimiento")).toBeInTheDocument();
    const body = JSON.parse(String((fetchMock.mock.calls[0][1] as RequestInit).body));
    expect(body).toMatchObject({ idempotency_key: "clave-pendiente-000001", items, payment_method: "CASH" });
    expect(trackingStore.get("o-7")).toBe("t-7");
  });

  it('after a 422 there is no "Reintentar envío", the cart is kept and a new submit uses a new key', async () => {
    sessionStorage.setItem(CART_KEY, JSON.stringify({ lines: [line] }));
    const fetchMock = queueFetch(
      jsonResponse(422, { detail: "Producto no disponible", code: "invalid_command" }),
      jsonResponse(201, created("o-2", "t-2")),
    );
    renderCheckout();
    fireEvent.click(screen.getByRole("button", { name: /confirmar pedido/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Revisa tu pedido");
    expect(screen.queryByRole("button", { name: /reintentar envío/i })).not.toBeInTheDocument();
    expect(screen.getByText(/2 × Clásica/)).toBeInTheDocument();

    const submit = screen.getByRole("button", { name: /confirmar pedido/i });
    expect(submit).toBeEnabled();
    fireEvent.click(submit);
    expect(await screen.findByText("seguimiento")).toBeInTheDocument();
    const keyOf = (call: number) =>
      JSON.parse(String((fetchMock.mock.calls[call][1] as RequestInit).body)).idempotency_key as string;
    expect(keyOf(1)).not.toBe(keyOf(0));
  });

  it('pending from a previous tab shows "Reintentar envío" on mount', () => {
    const items = [{ product_id: "p-1", cantidad: 1, modifier_ids: [] }];
    localStorage.setItem(
      PENDING_ORDER_KEY,
      JSON.stringify({ key: "clave-pendiente-000002", items, paymentMethod: "CASH", createdAt: Date.now() }),
    );
    renderCheckout();
    expect(screen.getByRole("button", { name: /reintentar envío/i })).toBeInTheDocument();
  });

  describe("pending order resolved in another tab", () => {
    const key = "clave-pendiente-000003";
    const name = PENDING_ORDER_PREFIX + key;

    function seedPending() {
      const items = [{ product_id: "p-1", cantidad: 1, modifier_ids: [] }];
      localStorage.setItem(name, JSON.stringify({ key, items, paymentMethod: "CASH", createdAt: Date.now() }));
    }
    function removedElsewhere(removed: string) {
      localStorage.removeItem(removed);
      act(() => void window.dispatchEvent(new StorageEvent("storage", { key: removed, newValue: null })));
    }

    it('hides "Reintentar envío" and enables submit', () => {
      sessionStorage.setItem(CART_KEY, JSON.stringify({ lines: [line] }));
      seedPending();
      renderCheckout();
      expect(screen.getByRole("button", { name: /confirmar pedido/i })).toBeDisabled();
      removedElsewhere(PENDING_ORDER_PREFIX + "otra-clave");
      expect(screen.getByRole("button", { name: /reintentar envío/i })).toBeInTheDocument();
      removedElsewhere(name);
      expect(screen.queryByRole("button", { name: /reintentar envío/i })).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: /confirmar pedido/i })).toBeEnabled();
    });

    it("retry of a vanished pending explains it and sends nothing", async () => {
      seedPending();
      const fetchMock = queueFetch();
      renderCheckout();
      localStorage.removeItem(name); // el evento `storage` aún no llegó
      fireEvent.click(screen.getByRole("button", { name: /reintentar envío/i }));
      expect(await screen.findByRole("alert")).toHaveTextContent("Ese envío ya no está pendiente");
      expect(screen.queryByRole("button", { name: /reintentar envío/i })).not.toBeInTheDocument();
      expect(fetchMock).not.toHaveBeenCalled();
    });
  });

  it("beforeunload is prevented only while sending", async () => {
    sessionStorage.setItem(CART_KEY, JSON.stringify({ lines: [line] }));
    let release: (response: Response) => void = () => undefined;
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => (release = resolve))));
    renderCheckout();
    const unload = () => {
      const event = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(event);
      return event.defaultPrevented;
    };
    expect(unload()).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: /confirmar pedido/i }));
    expect(unload()).toBe(true);
    await act(async () => release(jsonResponse(201, created("o-3", "t-3"))));
    expect(await screen.findByText("seguimiento")).toBeInTheDocument();
    expect(unload()).toBe(false);
  });

  it("empty cart without pending order points back to the menu", () => {
    renderCheckout();
    expect(screen.getByRole("link", { name: /volver al menú/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /confirmar pedido/i })).not.toBeInTheDocument();
  });
});
