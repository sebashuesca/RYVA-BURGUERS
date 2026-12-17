/** Utilidades de test para las pantallas de personal (no es código de producción). */

import type { ReactElement } from "react";
import { render } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";
import { AuthProvider } from "../auth/AuthProvider";
import { RequireRole } from "../auth/RequireRole";
import { SESSION_KEY, type Session } from "../auth/sessionStore";
import { LoginPage } from "../pages/LoginPage";
import { PasswordChangePage } from "../pages/PasswordChangePage";

export function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

/** Sustituye `fetch` por una cola de respuestas; cada llamada consume la siguiente. */
export function queueFetch(...responses: Response[]) {
  const mock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => {
    const next = responses.shift();
    if (!next) throw new Error("fetch inesperado");
    return next;
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

export function seedSession(partial: Partial<Session> = {}): Session {
  const session: Session = { token: "tok-1", role: "ADMIN", nombre: "Ana", mustChangePassword: false, ...partial };
  sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
  return session;
}

export function storedSession(): Session | null {
  const raw = sessionStorage.getItem(SESSION_KEY);
  return raw ? (JSON.parse(raw) as Session) : null;
}

export function tokenOut(overrides: Record<string, unknown> = {}) {
  return {
    access_token: "tok-new",
    token_type: "bearer",
    role: "ADMIN",
    user_id: "00000000-0000-0000-0000-000000000001",
    nombre: "Ana",
    must_change_password: false,
    ...overrides,
  };
}

export function renderStaff(initialPath: string, protectedElement: ReactElement = <p>zona protegida</p>) {
  return render(
    <MemoryRouter initialEntries={[initialPath]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AuthProvider>
        <Routes>
          <Route path="/staff/login" element={<LoginPage />} />
          <Route path="/staff/password" element={<PasswordChangePage />} />
          <Route
            path="/staff/*"
            element={<RequireRole roles={["ADMIN", "CASHIER", "KITCHEN"]}>{protectedElement}</RequireRole>}
          />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}
