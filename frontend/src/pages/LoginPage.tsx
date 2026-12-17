/** Login del personal con mensaje genérico y cuenta atrás ante 429. */

import { useEffect, useState, type FormEvent } from "react";
import { Navigate } from "react-router-dom";
import { ApiError } from "../api/errors";
import { useAuth } from "../auth/AuthProvider";
import { homePathFor } from "../auth/sessionStore";

const DEFAULT_LOCK_SECONDS = 900;

function messageFor(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code === "invalid_credentials") return "Correo o contraseña incorrectos";
    if (err.code === "network") return "Sin conexión con el servidor. Inténtalo de nuevo.";
    if (err.code === "forbidden") return err.detail;
  }
  return "No se pudo iniciar sesión. Inténtalo de nuevo.";
}

export function LoginPage() {
  const { session, login } = useAuth();
  const [correo, setCorreo] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [waitSeconds, setWaitSeconds] = useState(0);
  const [busy, setBusy] = useState(false);

  const locked = waitSeconds > 0;
  useEffect(() => {
    if (!locked) return;
    const id = setInterval(() => setWaitSeconds((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(id);
  }, [locked]);

  if (session) {
    return <Navigate to={session.mustChangePassword ? "/staff/password" : homePathFor(session.role)} replace />;
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (locked || busy) return;
    setBusy(true);
    setError(null);
    try {
      await login(correo.trim(), password);
    } catch (err) {
      setPassword("");
      if (err instanceof ApiError && err.code === "too_many_attempts") {
        setWaitSeconds(err.retryAfterSeconds ?? DEFAULT_LOCK_SECONDS);
      } else {
        setError(messageFor(err));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <main>
      <h1>Acceso del personal</h1>
      <form onSubmit={onSubmit} noValidate>
        <label>
          Correo
          <input type="email" autoComplete="username" value={correo} onChange={(e) => setCorreo(e.target.value)} />
        </label>
        <label>
          Contraseña
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {locked ? (
          <p role="alert">Demasiados intentos. Vuelve a intentarlo en {waitSeconds} s.</p>
        ) : (
          error && <p role="alert">{error}</p>
        )}
        <button type="submit" disabled={locked || busy}>
          Entrar
        </button>
      </form>
    </main>
  );
}
