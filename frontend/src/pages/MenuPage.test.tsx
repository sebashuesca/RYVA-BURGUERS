import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { Category } from "../api/catalog";
import { CartProvider } from "../cart/useCart";
import { jsonResponse, queueFetch } from "../test/fetchStubs";
import { MenuPage } from "./MenuPage";

const menu: Category[] = [
  {
    id: "c-2",
    nombre: "Bebidas",
    orden: 2,
    products: [{ id: "p-3", nombre: "Limonada", precio: "2.00", disponible: false, modifier_groups: [] }],
  },
  {
    id: "c-1",
    nombre: "Hamburguesas",
    orden: 1,
    products: [
      {
        id: "p-1",
        nombre: "Clásica",
        precio: "8.50",
        disponible: true,
        modifier_groups: [
          {
            id: "g-1",
            nombre: "Salsas",
            minimo: 1,
            maximo: 1,
            modifiers: [{ id: "m-1", nombre: "BBQ", precio_extra: "0.50" }],
          },
        ],
      },
    ],
  },
];

function renderMenu() {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <CartProvider>
        <MenuPage />
      </CartProvider>
    </MemoryRouter>,
  );
}

describe("MenuPage", () => {
  it("menu page renders categories in orden", async () => {
    const fetchMock = queueFetch(jsonResponse(200, menu));
    renderMenu();
    await screen.findByRole("heading", { name: "Hamburguesas" });
    const headings = screen.getAllByRole("heading", { level: 2 });
    expect(headings.map((h) => h.textContent)).toEqual(["Hamburguesas", "Bebidas", "Tu pedido"]);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/catalog/menu");
  });

  it("unavailable product has its add button disabled", async () => {
    queueFetch(jsonResponse(200, menu));
    renderMenu();
    const card = (await screen.findByText("Limonada")).closest("article")!;
    expect(within(card).getByText(/no disponible/i)).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: /añadir/i })).toBeDisabled();
  });

  it("enforces modifier minimum, then adds the line and shows the informative total", async () => {
    queueFetch(jsonResponse(200, menu));
    renderMenu();
    const card = (await screen.findByText("Clásica")).closest("article")!;
    fireEvent.click(within(card).getByRole("button", { name: /añadir/i }));
    expect(within(card).getByRole("alert")).toHaveTextContent(/al menos 1/);

    fireEvent.click(within(card).getByLabelText(/BBQ/));
    fireEvent.click(within(card).getByRole("button", { name: /añadir/i }));
    const cart = screen.getByRole("region", { name: /tu pedido/i });
    expect(within(cart).getByText(/Clásica/)).toBeInTheDocument();
    expect(within(cart).getByText(/Total estimado: \$9\.00/)).toBeInTheDocument();
  });

  it("shows an error when the menu cannot be loaded", async () => {
    queueFetch(jsonResponse(500, { detail: "boom" }));
    renderMenu();
    expect(await screen.findByRole("alert")).toHaveTextContent(/no se pudo cargar/i);
  });
});
