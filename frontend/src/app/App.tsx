import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "../auth/AuthProvider";
import { LoginPage } from "../pages/LoginPage";
import { PasswordChangePage } from "../pages/PasswordChangePage";

const ROUTER_FUTURE = { v7_startTransition: true, v7_relativeSplatPath: true } as const;

export function App() {
  return (
    <BrowserRouter future={ROUTER_FUTURE}>
      <AuthProvider>
        <Routes>
          <Route path="/staff/login" element={<LoginPage />} />
          <Route path="/staff/password" element={<PasswordChangePage />} />
          <Route path="*" element={<p>RYVA BURGERS</p>} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
