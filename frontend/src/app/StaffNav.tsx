/** Navegación del área de personal según el rol, con cierre de sesión. */

import { NavLink } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import type { Role } from "../auth/sessionStore";

const LINKS: { to: string; label: string; roles: readonly Role[] }[] = [
  { to: "/staff/admin", label: "Bandeja", roles: ["ADMIN"] },
  { to: "/staff/pos", label: "POS", roles: ["ADMIN", "CASHIER"] },
  { to: "/staff/cocina", label: "Cocina", roles: ["ADMIN", "CASHIER", "KITCHEN"] },
  { to: "/staff/password", label: "Contraseña", roles: ["ADMIN", "CASHIER", "KITCHEN"] },
];

export function StaffNav() {
  const { session, logout } = useAuth();
  if (!session) return null;
  return (
    <nav aria-label="Personal">
      {LINKS.filter((l) => l.roles.includes(session.role)).map((l) => (
        <NavLink key={l.to} to={l.to}>
          {l.label}
        </NavLink>
      ))}{" "}
      <span>{session.nombre}</span>{" "}
      <button type="button" onClick={() => logout()}>
        Salir
      </button>
    </nav>
  );
}
