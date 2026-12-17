import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PublicOrder } from "../api/orders";
import { trackingStore } from "../orders/trackingStore";
import { jsonResponse, queueFetch } from "../test/fetchStubs";
import { TrackingPage } from "./TrackingPage";

function order(overrides: Partial<PublicOrder> = {}): PublicOrder {
  return {
    id: "o-1",
    origen: "WEB",
    estado: "PENDING",
    total: "17.00",
    tiempo_estimado: null,
    items: [],
    payments: [{ id: "pay-1", order_id: "o-1", metodo: "CASH", estado: "PENDING", monto: "17.00" }],
    ...overrides,
  };
}

const transfer = (estado: string) => [{ id: "pay-1", order_id: "o-1", metodo: "TRANSFER", estado, monto: "17.00" }];

function renderTracking(id = "o-1") {
  return render(
    <MemoryRouter initialEntries={[`/pedido/${id}`]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        <Route path="/pedido/:id" element={<TrackingPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

const headerOf = (call: unknown[], name: string) => new Headers((call[1] as RequestInit).headers).get(name);

describe("TrackingPage", () => {
  beforeEach(() => {
    trackingStore.save("o-1", "tok-secreto");
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("pending web order waits for the restaurant and sends X-Order-Token", async () => {
    const fetchMock = queueFetch(jsonResponse(200, order()));
    renderTracking();
    expect(await screen.findByText("Esperando confirmación del restaurante")).toBeInTheDocument();
    expect(fetchMock.mock.calls[0][0]).toBe("/api/orders/orders/o-1");
    expect(headerOf(fetchMock.mock.calls[0], "X-Order-Token")).toBe("tok-secreto");
  });

  it("404 clears tracking entry", async () => {
    queueFetch(jsonResponse(404, { detail: "Pedido no encontrado", code: "not_found" }));
    renderTracking();
    expect(await screen.findByText("Pedido no encontrado o enlace caducado")).toBeInTheDocument();
    expect(trackingStore.get("o-1")).toBeNull();
  });

  it("404 with a token replaced by another tab switches to the new token instead of deleting it", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const fetchMock = queueFetch(
      jsonResponse(200, order({ estado: "PENDING" })),
      jsonResponse(404, { detail: "Pedido no encontrado", code: "not_found" }),
      jsonResponse(200, order({ estado: "ACCEPTED" })),
    );
    renderTracking();
    await screen.findByText("Esperando confirmación del restaurante");

    // Otra pestaña reintentó el alta con la misma clave: el servidor mató el token viejo.
    trackingStore.save("o-1", "tok-nuevo");
    await act(async () => {
      vi.advanceTimersByTime(10_000);
    });
    expect(await screen.findByText("Pedido aceptado")).toBeInTheDocument();
    expect(headerOf(fetchMock.mock.calls[1], "X-Order-Token")).toBe("tok-secreto");
    expect(headerOf(fetchMock.mock.calls[2], "X-Order-Token")).toBe("tok-nuevo");
    expect(trackingStore.get("o-1")).toBe("tok-nuevo");
  });

  it("without a stored token shows not found and calls nothing", () => {
    const fetchMock = queueFetch();
    renderTracking("o-desconocido");
    expect(screen.getByText("Pedido no encontrado o enlace caducado")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("declare sends X-Order-Token", async () => {
    const fetchMock = queueFetch(
      jsonResponse(200, order({ payments: transfer("PENDING") })),
      jsonResponse(200, transfer("DECLARED")[0]),
      jsonResponse(200, order({ payments: transfer("DECLARED") })),
    );
    renderTracking();
    fireEvent.click(await screen.findByRole("button", { name: "Ya transferí" }));
    expect(await screen.findByText("Transferencia en revisión por el administrador")).toBeInTheDocument();
    const declare = fetchMock.mock.calls[1];
    expect(declare[0]).toBe("/api/orders/orders/o-1/payment/declare");
    expect((declare[1] as RequestInit).method).toBe("POST");
    expect(headerOf(declare, "X-Order-Token")).toBe("tok-secreto");
    expect(screen.queryByRole("button", { name: "Ya transferí" })).not.toBeInTheDocument();
  });

  it("polling stops at DELIVERED", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const fetchMock = queueFetch(
      jsonResponse(200, order({ estado: "PREPARING" })),
      jsonResponse(200, order({ estado: "DELIVERED" })),
    );
    renderTracking();
    expect(await screen.findByText("En preparación")).toBeInTheDocument();

    await act(async () => {
      vi.advanceTimersByTime(10_000);
    });
    expect(await screen.findByText("Entregado")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);

    await act(async () => {
      vi.advanceTimersByTime(60_000);
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("network error keeps the entry and retries on the next tick", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockRejectedValueOnce(new TypeError("Failed to fetch"))
        .mockResolvedValueOnce(jsonResponse(200, order({ estado: "ACCEPTED" }))),
    );
    renderTracking();
    expect(await screen.findByRole("status")).toHaveTextContent(/sin conexión/i);
    await act(async () => {
      vi.advanceTimersByTime(10_000);
    });
    expect(await screen.findByText("Pedido aceptado")).toBeInTheDocument();
    expect(trackingStore.get("o-1")).toBe("tok-secreto");
  });
});
