import { useEffect } from "react";
import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useAuth } from "./AuthProvider";
import { jsonResponse, queueFetch, renderStaff, seedSession, storedSession, tokenOut } from "../test/staffHarness";

/** Página protegida mínima que hace una llamada autenticada al montarse. */
function CallsApi() {
  const { authedFetch } = useAuth();
  useEffect(() => {
    authedFetch("/api/orders/orders").catch(() => undefined);
  }, [authedFetch]);
  return <p>zona protegida</p>;
}

describe("AuthProvider", () => {
  it("403 password_change_required on any call redirects to password page", async () => {
    seedSession();
    queueFetch(jsonResponse(403, { detail: "Debes cambiar tu contraseña", code: "password_change_required" }));
    renderStaff("/staff/admin", <CallsApi />);
    expect(await screen.findByRole("heading", { name: /cambiar contraseña/i })).toBeInTheDocument();
    expect(storedSession()?.mustChangePassword).toBe(true);
  });

  it("401 logs out and clears sessionStorage", async () => {
    seedSession();
    queueFetch(jsonResponse(401, { detail: "Token inválido", code: "authentication_required" }));
    renderStaff("/staff/admin", <CallsApi />);
    expect(await screen.findByRole("heading", { name: /acceso del personal/i })).toBeInTheDocument();
    expect(storedSession()).toBeNull();
  });

  it("sends the stored token as Bearer", async () => {
    seedSession({ token: "tok-abc" });
    const fetchMock = queueFetch(jsonResponse(200, []));
    renderStaff("/staff/admin", <CallsApi />);
    await screen.findByText("zona protegida");
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const init = fetchMock.mock.calls[0][1] ?? {};
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer tok-abc");
  });

  it("changePassword replaces stored token", async () => {
    seedSession({ token: "tok-old", mustChangePassword: true });
    const fetchMock = queueFetch(jsonResponse(200, tokenOut({ access_token: "tok-new" })));
    renderStaff("/staff/password");
    fireEvent.change(screen.getByLabelText(/contraseña actual/i), { target: { value: "Temporal-123456" } });
    fireEvent.change(screen.getByLabelText(/^nueva contraseña/i), { target: { value: "Otra-clave-segura-1" } });
    fireEvent.change(screen.getByLabelText(/repite/i), { target: { value: "Otra-clave-segura-1" } });
    fireEvent.click(screen.getByRole("button", { name: /guardar/i }));
    expect(await screen.findByText("zona protegida")).toBeInTheDocument();
    const [path, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(path).toBe("/api/identity/password/change");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer tok-old");
    expect(storedSession()).toMatchObject({ token: "tok-new", mustChangePassword: false });
  });

  it("without session the protected route goes to login", async () => {
    renderStaff("/staff/admin");
    expect(await screen.findByRole("heading", { name: /acceso del personal/i })).toBeInTheDocument();
  });
});
