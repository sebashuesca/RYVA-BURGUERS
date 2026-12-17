import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { jsonResponse, queueFetch, renderStaff, storedSession, tokenOut } from "../test/staffHarness";

function submitLogin(correo = "ana@ryva.test", password = "una-clave") {
  fireEvent.change(screen.getByLabelText(/correo/i), { target: { value: correo } });
  fireEvent.change(screen.getByLabelText(/contraseña/i), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: /entrar/i }));
}

describe("LoginPage", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("successful login stores session and opens the staff area", async () => {
    const fetchMock = queueFetch(jsonResponse(200, tokenOut({ role: "KITCHEN", nombre: "Kiko" })));
    renderStaff("/staff/login");
    submitLogin();
    expect(await screen.findByText("zona protegida")).toBeInTheDocument();
    const [path, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(path).toBe("/api/identity/login");
    expect(JSON.parse(String(init.body))).toEqual({ correo: "ana@ryva.test", password: "una-clave" });
    expect(storedSession()).toEqual({ token: "tok-new", role: "KITCHEN", nombre: "Kiko", mustChangePassword: false });
  });

  it("must_change_password redirects to password page", async () => {
    queueFetch(jsonResponse(200, tokenOut({ must_change_password: true })));
    renderStaff("/staff/login");
    submitLogin();
    expect(await screen.findByRole("heading", { name: /cambiar contraseña/i })).toBeInTheDocument();
  });

  it("invalid_credentials shows generic message", async () => {
    queueFetch(jsonResponse(401, { detail: "El correo no existe", code: "invalid_credentials" }));
    renderStaff("/staff/login");
    submitLogin();
    expect(await screen.findByRole("alert")).toHaveTextContent("Correo o contraseña incorrectos");
    expect(screen.queryByText(/no existe/i)).not.toBeInTheDocument();
    expect(storedSession()).toBeNull();
  });

  it("429 shows countdown and disables submit until zero", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    queueFetch(jsonResponse(429, { detail: "Demasiados intentos", code: "too_many_attempts" }, { "Retry-After": "3" }));
    renderStaff("/staff/login");
    submitLogin();
    expect(await screen.findByRole("alert")).toHaveTextContent("3 s");
    const button = screen.getByRole("button", { name: /entrar/i });
    expect(button).toBeDisabled();

    act(() => vi.advanceTimersByTime(1000));
    expect(screen.getByRole("alert")).toHaveTextContent("2 s");
    expect(button).toBeDisabled();

    act(() => vi.advanceTimersByTime(2000));
    expect(button).toBeEnabled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("network failure shows a connection message", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    renderStaff("/staff/login");
    submitLogin();
    expect(await screen.findByRole("alert")).toHaveTextContent(/conexión/i);
  });
});
