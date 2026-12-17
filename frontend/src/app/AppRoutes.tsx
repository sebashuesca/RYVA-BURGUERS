/** Tabla de rutas de la SPA (pública y de personal). */

import type { ReactNode } from "react";
import { Route, Routes } from "react-router-dom";
import { RequireRole } from "../auth/RequireRole";
import type { Role } from "../auth/sessionStore";
import { AdminOrdersPage } from "../pages/AdminOrdersPage";
import { CheckoutPage } from "../pages/CheckoutPage";
import { KdsPage } from "../pages/KdsPage";
import { LoginPage } from "../pages/LoginPage";
import { MenuPage } from "../pages/MenuPage";
import { PasswordChangePage } from "../pages/PasswordChangePage";
import { PosPage } from "../pages/PosPage";
import { TrackingPage } from "../pages/TrackingPage";
import { StaffNav } from "./StaffNav";

function Staff({ roles, children }: { roles: readonly Role[]; children: ReactNode }) {
  return (
    <RequireRole roles={roles}>
      <StaffNav />
      {children}
    </RequireRole>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<MenuPage />} />
      <Route path="/checkout" element={<CheckoutPage />} />
      <Route path="/pedido/:id" element={<TrackingPage />} />
      <Route path="/staff/login" element={<LoginPage />} />
      <Route path="/staff/password" element={<PasswordChangePage />} />
      <Route
        path="/staff/cocina"
        element={
          <Staff roles={["KITCHEN", "ADMIN", "CASHIER"]}>
            <KdsPage />
          </Staff>
        }
      />
      <Route
        path="/staff/pos"
        element={
          <Staff roles={["CASHIER", "ADMIN"]}>
            <PosPage />
          </Staff>
        }
      />
      <Route
        path="/staff/admin"
        element={
          <Staff roles={["ADMIN"]}>
            <AdminOrdersPage />
          </Staff>
        }
      />
      <Route path="*" element={<p>Página no encontrada</p>} />
    </Routes>
  );
}
