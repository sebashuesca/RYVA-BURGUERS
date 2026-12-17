/** Sesión de personal en `sessionStorage` (se pierde al cerrar la pestaña; nunca en la URL). */

export const SESSION_KEY = "ryva.session";

export const STAFF_ROLES = ["ADMIN", "CASHIER", "KITCHEN"] as const;
export type Role = (typeof STAFF_ROLES)[number];

export type Session = {
  token: string;
  role: Role;
  nombre: string;
  mustChangePassword: boolean;
};

export function isRole(value: unknown): value is Role {
  return typeof value === "string" && (STAFF_ROLES as readonly string[]).includes(value);
}

function isSession(value: unknown): value is Session {
  if (!value || typeof value !== "object") return false;
  const s = value as Record<string, unknown>;
  return (
    typeof s.token === "string" &&
    s.token.length > 0 &&
    isRole(s.role) &&
    typeof s.nombre === "string" &&
    typeof s.mustChangePassword === "boolean"
  );
}

export function loadSession(): Session | null {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    return isSession(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function saveSession(session: Session): void {
  sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
}

export function clearSession(): void {
  sessionStorage.removeItem(SESSION_KEY);
}

/** Pantalla de inicio de cada rol dentro del área de personal. */
export function homePathFor(role: Role): string {
  switch (role) {
    case "ADMIN":
      return "/staff/admin";
    case "CASHIER":
      return "/staff/pos";
    case "KITCHEN":
      return "/staff/cocina";
  }
}
