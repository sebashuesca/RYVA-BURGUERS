/** Cliente HTTP del servicio identity. */

import { apiFetch } from "./http";

export type TokenOut = {
  access_token: string;
  token_type: string;
  role: string;
  user_id: string;
  nombre: string;
  must_change_password: boolean;
};

export function login(correo: string, password: string): Promise<TokenOut> {
  return apiFetch<TokenOut>("/api/identity/login", { method: "POST", body: { correo, password } });
}

/**
 * Rota la contraseña. Sin `onUnauthorized`: un 401 aquí suele ser "contraseña actual
 * incorrecta" (`invalid_credentials`) y no debe cerrar la sesión; quien llama decide.
 */
export function changePassword(token: string, currentPassword: string, newPassword: string): Promise<TokenOut> {
  return apiFetch<TokenOut>("/api/identity/password/change", {
    method: "POST",
    token,
    body: { current_password: currentPassword, new_password: newPassword },
  });
}
