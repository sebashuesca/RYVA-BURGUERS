import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "../auth/AuthProvider";
import { CartProvider } from "../cart/useCart";
import { CheckoutPage } from "../pages/CheckoutPage";
import { LoginPage } from "../pages/LoginPage";
import { MenuPage } from "../pages/MenuPage";
import { PasswordChangePage } from "../pages/PasswordChangePage";
import { TrackingPage } from "../pages/TrackingPage";

const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true } as const;

export function App() {
  return (
    <BrowserRouter future={ROUTER_FUTURE}>
      <AuthProvider>
        <CartProvider>
          <Routes>
            <Route path="/" element={<MenuPage />} />
            <Route path="/checkout" element={<CheckoutPage />} />
            <Route path="/pedido/:id" element={<TrackingPage />} />
            <Route path="/staff/login" element={<LoginPage />} />
            <Route path="/staff/password" element={<PasswordChangePage />} />
            <Route path="*" element={<p>Página no encontrada</p>} />
          </Routes>
        </CartProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}
