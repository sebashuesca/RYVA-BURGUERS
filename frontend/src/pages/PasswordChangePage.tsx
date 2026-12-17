/** Cambio de contraseña (obligatorio tras un alta o reseteo). El servidor decide la política. */

import { useState, type FormEvent } from "react";
import { Navigate } from "react-router-dom";
import { ApiError } from "../api/errors";
import { useAuth } from "../auth/AuthProvider";
import { homePathFor } from "../auth/sessionStore";

function messageFor(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code === "invalid_credentials") return "Contraseña actual incorrecta";
    if (err.code === "invalid_command") return err.detail;
    if (err.code === "too_many_attempts") {
      return `Demasiados intentos. Vuelve a intentarlo en ${err.retryAfterSeconds ?? 900} s.`;
    }
    if (err.code === "network") return "Sin conexión con el servidor. Inténtalo de nuevo.";
  }
  return "No se pudo cambiar la contraseña. Inténtalo de nuevo.";
}

export function PasswordChangePage() {
  const { session, changePassword } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  if (!session) return <Navigate to="/staff/login" replace />;
  if (done) return <Navigate to={homePathFor(session.role)} replace />;

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (next !== repeat) {
      setError("Las contraseñas nuevas no coinciden");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await changePassword(current, next);
      setDone(true);
    } catch (err) {
      setError(messageFor(err));
      setBusy(false);
    }
  }

  return (
    <main>
      <h1>Cambiar contraseña</h1>
      {session.mustChangePassword && <p>Antes de continuar debes elegir una contraseña nueva.</p>}
      <p>Entre 12 y 128 caracteres, distinta de la actual y sin tu usuario de correo.</p>
      <form onSubmit={onSubmit} noValidate>
        <label>
          Contraseña actual
          <input
            type="password"
            autoComplete="current-password"
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
        </label>
        <label>
          Nueva contraseña
          <input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
        </label>
        <label>
          Repite la nueva contraseña
          <input
            type="password"
            autoComplete="new-password"
            value={repeat}
            onChange={(e) => setRepeat(e.target.value)}
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <button type="submit" disabled={busy}>
          Guardar
        </button>
      </form>
    </main>
  );
}
