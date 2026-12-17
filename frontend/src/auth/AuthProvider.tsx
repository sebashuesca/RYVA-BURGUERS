/** Contexto de sesión del personal: login, rotación obligatoria y llamadas autenticadas. */

import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { ApiError } from "../api/errors";
import { apiFetch, type ApiFetchOptions } from "../api/http";
import * as identity from "../api/identity";
import { clearSession, isRole, loadSession, saveSession, type Session } from "./sessionStore";

export type AuthContextValue = {
  session: Session | null;
  login(correo: string, password: string): Promise<Session>;
  changePassword(current: string, next: string): Promise<Session>;
  logout(): void;
  authedFetch: typeof apiFetch;
};

const AuthContext = createContext<AuthContextValue | null>(null);

function sessionFrom(out: identity.TokenOut): Session {
  if (!isRole(out.role)) {
    throw new ApiError(403, "forbidden", "Tu usuario no tiene un rol del personal");
  }
  return { token: out.access_token, role: out.role, nombre: out.nombre, mustChangePassword: out.must_change_password };
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(() => loadSession());
  // Ref para que `authedFetch` sea estable y siempre use el token vigente.
  const sessionRef = useRef(session);

  const store = useCallback((next: Session | null) => {
    sessionRef.current = next;
    if (next) saveSession(next);
    else clearSession();
    setSession(next);
  }, []);

  const logout = useCallback(() => store(null), [store]);

  const login = useCallback(
    async (correo: string, password: string) => {
      const next = sessionFrom(await identity.login(correo, password));
      store(next);
      return next;
    },
    [store],
  );

  const changePassword = useCallback(
    async (current: string, nextPassword: string) => {
      const active = sessionRef.current;
      if (!active) throw new ApiError(401, "authentication_required", "Sesión caducada");
      try {
        const next = sessionFrom(await identity.changePassword(active.token, current, nextPassword));
        store(next);
        return next;
      } catch (err) {
        // 401 que no es "contraseña actual incorrecta" = token muerto: fuera.
        if (err instanceof ApiError && err.status === 401 && err.code !== "invalid_credentials") store(null);
        throw err;
      }
    },
    [store],
  );

  const authedFetch = useCallback(
    async <T,>(path: string, opts: ApiFetchOptions = {}): Promise<T> => {
      const active = sessionRef.current;
      try {
        return await apiFetch<T>(path, {
          ...opts,
          token: opts.token ?? active?.token,
          onUnauthorized: () => {
            opts.onUnauthorized?.();
            store(null);
          },
        });
      } catch (err) {
        const current = sessionRef.current;
        if (err instanceof ApiError && err.code === "password_change_required" && current) {
          store({ ...current, mustChangePassword: true });
        }
        throw err;
      }
    },
    [store],
  ) as typeof apiFetch;

  const value = useMemo<AuthContextValue>(
    () => ({ session, login, changePassword, logout, authedFetch }),
    [session, login, changePassword, logout, authedFetch],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth fuera de <AuthProvider>");
  return ctx;
}
