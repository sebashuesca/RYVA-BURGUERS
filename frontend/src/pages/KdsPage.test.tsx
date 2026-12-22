import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthProvider";
import type { Role } from "../auth/sessionStore";
import type { Ticket } from "../kitchen/ticketsModel";
import { jsonResponse } from "../test/fetchStubs";
import { seedSession, storedSession } from "../test/staffHarness";
import { KDS_RESYNC_MS, KdsPage } from "./KdsPage";

const encoder = new TextEncoder();

function ticket(order_id: string, estado: string): Ticket {
  return {
    order_id,
    origen: "POS",
    estado,
    total: "9.00",
    tiempo_estimado: 15,
    aceptado_en: "2026-12-17T12:00:00Z",
    items: [{ nombre: "Clásica", cantidad: 2, notas: "sin cebolla", modificadores: ["BBQ"] }],
  };
}

/** Stream que se queda abierto y deja empujar trozos desde el test. */
function openStream() {
  let push: (text: string) => void = () => undefined;
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      push = (text) => controller.enqueue(encoder.encode(text));
    },
  });
  return { response: new Response(body, { status: 200 }), push: (t: string) => push(t) };
}

function routeFetch(handlers: Record<string, () => Response | Promise<Response>>) {
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${String(input)}`;
    const handler = handlers[key];
    if (!handler) throw new Error(`fetch inesperado: ${key}`);
    return handler();
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

function renderKds(role: Role) {
  seedSession({ role, token: `tok-${role}` });
  return render(
    <MemoryRouter initialEntries={["/staff/cocina"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AuthProvider>
        <Routes>
          <Route path="/staff/cocina" element={<KdsPage />} />
          <Route path="/staff/login" element={<p>login</p>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

afterEach(() => vi.useRealTimers());

describe("KdsPage", () => {
  describe("periodic resync while connected", () => {
    const tick = () => act(async () => vi.advanceTimersByTimeAsync(KDS_RESYNC_MS));

    it("shows an order whose kitchen event was lost", async () => {
      vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
      let queue: Ticket[] = [];
      routeFetch({
        "GET /api/kitchen/stream": () => openStream().response,
        "GET /api/kitchen/tickets": () => jsonResponse(200, queue),
      });
      renderKds("KITCHEN");
      await screen.findByText("En vivo");
      queue = [ticket("o-perdido", "ACCEPTED")]; // aceptado en BD, sin evento en el stream
      await tick();
      expect(await screen.findByText(/o-perdido/)).toBeInTheDocument();
    });

    it("a list requested before a live event does not hide that event", async () => {
      vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
      const stream = openStream();
      const lists: (() => Response | Promise<Response>)[] = [() => jsonResponse(200, [])];
      routeFetch({
        "GET /api/kitchen/stream": () => stream.response,
        "GET /api/kitchen/tickets": () => lists.shift()!(),
      });
      renderKds("KITCHEN");
      await screen.findByText("En vivo");
      let release: (response: Response) => void = () => undefined;
      lists.push(() => new Promise<Response>((resolve) => (release = resolve)));
      await tick();
      stream.push(`event: ticket\ndata: ${JSON.stringify(ticket("o-nuevo", "ACCEPTED"))}\n\n`);
      expect(await screen.findByText(/o-nuevo/)).toBeInTheDocument();
      await act(async () => release(jsonResponse(200, [])));
      expect(screen.getByText(/o-nuevo/)).toBeInTheDocument();
    });
  });

  it("cashier sees deliver but not start", async () => {
    const stream = openStream();
    routeFetch({
      "GET /api/kitchen/stream": () => stream.response,
      "GET /api/kitchen/tickets": () => jsonResponse(200, [ticket("o-1", "ACCEPTED"), ticket("o-2", "READY")]),
    });
    renderKds("CASHIER");
    const nuevo = (await screen.findByText(/o-1/)).closest("article")!;
    const listo = screen.getByText(/o-2/).closest("article")!;
    expect(within(nuevo).queryByRole("button")).not.toBeInTheDocument();
    expect(within(listo).getByRole("button", { name: /entregar/i })).toBeInTheDocument();
    expect(within(nuevo).getByText(/sin cebolla/)).toBeInTheDocument();
  });

  it("kitchen starts a ticket and live events update the queue", async () => {
    const stream = openStream();
    const fetchMock = routeFetch({
      "GET /api/kitchen/stream": () => stream.response,
      "GET /api/kitchen/tickets": () => jsonResponse(200, [ticket("o-1", "ACCEPTED")]),
      "POST /api/kitchen/tickets/o-1/start": () => jsonResponse(200, ticket("o-1", "PREPARING")),
    });
    renderKds("KITCHEN");
    fireEvent.click(await screen.findByRole("button", { name: /empezar/i }));
    expect(await screen.findByRole("button", { name: /listo/i })).toBeInTheDocument();
    const startCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/start"))!;
    expect(new Headers(startCall[1]?.headers).get("Authorization")).toBe("Bearer tok-KITCHEN");

    stream.push(`event: ticket\ndata: ${JSON.stringify(ticket("o-5", "ACCEPTED"))}\n\n`);
    expect(await screen.findByText(/o-5/)).toBeInTheDocument();
    stream.push(`event: ticket\ndata: ${JSON.stringify({ ...ticket("o-1", "DELIVERED") })}\n\n`);
    await vi.waitFor(() => expect(screen.queryByText(/o-1/)).not.toBeInTheDocument());
  });

  it("revoked event logs out and goes to login", async () => {
    const stream = openStream();
    routeFetch({
      "GET /api/kitchen/stream": () => stream.response,
      "GET /api/kitchen/tickets": () => jsonResponse(200, []),
    });
    renderKds("KITCHEN");
    await screen.findByText(/no hay pedidos/i);
    stream.push("event: revoked\ndata: {}\n\n");
    expect(await screen.findByText("login")).toBeInTheDocument();
    expect(storedSession()).toBeNull();
  });
});
