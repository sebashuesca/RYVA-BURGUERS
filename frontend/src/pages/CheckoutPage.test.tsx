import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { CART_KEY, CartProvider } from "../cart/useCart";
import { PENDING_ORDER_KEY } from "../orders/submitOrder";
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

describe("CheckoutPage", () => {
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

  it("empty cart without pending order points back to the menu", () => {
    renderCheckout();
    expect(screen.getByRole("link", { name: /volver al menú/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /confirmar pedido/i })).not.toBeInTheDocument();
  });
});
