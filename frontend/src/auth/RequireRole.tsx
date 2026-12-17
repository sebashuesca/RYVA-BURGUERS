/** Guarda de rutas del personal: sesión, rotación pendiente y rol permitido. */

import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "./AuthProvider";
import { homePathFor, type Role } from "./sessionStore";

export function RequireRole({ roles, children }: { roles: readonly Role[]; children: ReactNode }) {
  const { session } = useAuth();
  if (!session) return <Navigate to="/staff/login" replace />;
  if (session.mustChangePassword) return <Navigate to="/staff/password" replace />;
  if (!roles.includes(session.role)) return <Navigate to={homePathFor(session.role)} replace />;
  return <>{children}</>;
}
