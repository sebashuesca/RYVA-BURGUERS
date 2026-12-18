import { useEffect } from "react";
import { act, fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useAuth, type AuthContextValue } from "./AuthProvider";
import { jsonResponse, queueFetch, renderStaff, seedSession, storedSession, tokenOut } from "../test/staffHarness";

/** Expone el contexto de sesión al test. */
let current: AuthContextValue | null = null;
function Probe() {
  current = useAuth();
  return <p>zona protegida</p>;
}
function probe(): AuthContextValue {
  if (!current) throw new Error("Probe sin montar");
  return current;
}

/** Primer fetch queda colgado hasta `release`; el segundo es un login correcto con `tok-new`. */
function deferredThenLogin() {
  let release: (response: Response) => void = () => undefined;
  const fetchMock = vi
    .fn<(input: RequestInfo | URL, init?: RequestInit) => Promise<Response>>()
    .mockImplementationOnce(() => new Promise<Response>((resolve) => (release = resolve)))
    .mockResolvedValueOnce(jsonResponse(200, tokenOut({ access_token: "tok-new" })));
  vi.stubGlobal("fetch", fetchMock);
  return { release: (response: Response) => release(response) };
}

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

  it("late 401 from a previous token keeps the new session", async () => {
    seedSession({ token: "tok-old" });
    const late = deferredThenLogin();
    renderStaff("/staff/admin", <Probe />);
    await screen.findByText(/zona protegida/);
    const pending = probe().authedFetch("/api/orders/orders").catch(() => undefined);
    await act(async () => {
      await probe().login("ana@ryva.mx", "Otra-clave-segura-1");
    });
    await act(async () => {
      late.release(jsonResponse(401, { detail: "Token inválido", code: "authentication_required" }));
      await pending;
    });
    expect(storedSession()?.token).toBe("tok-new");
    expect(screen.getByText(/zona protegida/)).toBeInTheDocument();
  });

  it("late 403 password_change_required from a previous token does not flag the new session", async () => {
    seedSession({ token: "tok-old" });
    const late = deferredThenLogin();
    renderStaff("/staff/admin", <Probe />);
    await screen.findByText(/zona protegida/);
    const pending = probe().authedFetch("/api/orders/orders").catch(() => undefined);
    await act(async () => {
      await probe().login("ana@ryva.mx", "Otra-clave-segura-1");
    });
    await act(async () => {
      late.release(jsonResponse(403, { detail: "Debes cambiar tu contraseña", code: "password_change_required" }));
      await pending;
    });
    expect(storedSession()).toMatchObject({ token: "tok-new", mustChangePassword: false });
  });

  it("logout(token) ignores a token that is no longer current", async () => {
    seedSession({ token: "tok-new" });
    queueFetch();
    renderStaff("/staff/admin", <Probe />);
    await screen.findByText(/zona protegida/);
    act(() => probe().logout("tok-old"));
    expect(storedSession()?.token).toBe("tok-new");
    act(() => probe().logout("tok-new"));
    expect(storedSession()).toBeNull();
  });

  it("without session the protected route goes to login", async () => {
    renderStaff("/staff/admin");
    expect(await screen.findByRole("heading", { name: /acceso del personal/i })).toBeInTheDocument();
  });
});
