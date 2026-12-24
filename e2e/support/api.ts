/** Llamadas directas al gateway: preparan datos y comprueban lo que ve el servidor. */

import { randomBytes, randomUUID } from "node:crypto";
import { ADMIN_TOKEN_VAR, BASE_URL } from "./env";

export type Role = "ADMIN" | "CASHIER" | "KITCHEN";
export type Staff = { id: string; correo: string; password: string; token: string };
export type ApiResult = { status: number; body: any };

type CallOptions = { method?: string; token?: string; orderToken?: string; body?: unknown };

export async function call(path: string, opts: CallOptions = {}): Promise<ApiResult> {
  const headers: Record<string, string> = {};
  if (opts.token) headers.Authorization = `Bearer ${opts.token}`;
  if (opts.orderToken) headers["X-Order-Token"] = opts.orderToken;
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(BASE_URL + path, {
    method: opts.method ?? "GET",
    headers,
    body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
  });
  const text = await response.text();
  let body: any = text;
  try {
    body = JSON.parse(text);
  } catch {
    // Respuesta que no es JSON: se devuelve el texto.
  }
  return { status: response.status, body };
}

async function must(path: string, opts: CallOptions = {}): Promise<any> {
  const { status, body } = await call(path, opts);
  if (status < 200 || status >= 300) {
    throw new Error(`${opts.method ?? "GET"} ${path} respondió ${status}: ${JSON.stringify(body?.detail ?? body)}`);
  }
  return body;
}

export function newPassword(): string {
  return randomBytes(18).toString("base64url");
}

export function adminToken(): string {
  const token = process.env[ADMIN_TOKEN_VAR];
  if (!token) throw new Error("global-setup no dejó el token del ADMIN");
  return token;
}

/** Entra y rota la contraseña de un solo uso. Devuelve la nueva y su token. */
export async function rotate(correo: string, oneTime: string): Promise<{ password: string; token: string }> {
  const { access_token } = await must("/api/identity/login", { method: "POST", body: { correo, password: oneTime } });
  const password = newPassword();
  const changed = await must("/api/identity/password/change", {
    method: "POST",
    token: access_token,
    body: { current_password: oneTime, new_password: password },
  });
  return { password, token: changed.access_token };
}

/** Cuenta nueva con correo único: ninguna prueba comparte sesión ni contador de intentos. */
export async function createStaff(role: Role, opts: { rotated?: boolean } = {}): Promise<Staff> {
  const roles: { id: string; nombre: string }[] = await must("/api/admin/roles", { token: adminToken() });
  const correo = `e2e-${randomUUID()}@ryva-burgers.com`;
  const oneTime = newPassword();
  const { id } = await must("/api/admin/users", {
    method: "POST",
    token: adminToken(),
    body: { role_id: roles.find((r) => r.nombre === role)!.id, nombre: `E2E ${role}`, correo, password: oneTime },
  });
  if (opts.rotated === false) return { id, correo, password: oneTime, token: "" };
  return { id, correo, ...(await rotate(correo, oneTime)) };
}

export async function deactivate(staff: Staff): Promise<void> {
  await must(`/api/admin/users/${staff.id}`, { method: "PATCH", token: adminToken(), body: { activo: false } });
}

/** Pedidos en la cola de cocina, según el servidor. */
export async function kitchenOrderIds(): Promise<string[]> {
  const tickets: { order_id: string }[] = await must("/api/kitchen/tickets", { token: adminToken() });
  return tickets.map((ticket) => ticket.order_id);
}

/** Ventas que un cajero tiene registradas: con cuentas únicas, son exactamente las de su prueba. */
export async function posOrdersOf(staff: Staff): Promise<{ id: string; estado: string; payments: { id: string }[] }[]> {
  const orders = await must("/api/admin/orders?origen=POS", { token: adminToken() });
  return orders.filter((order: { user_id: string }) => order.user_id === staff.id);
}

/** Pedido web público en efectivo, tal como lo mandaría el checkout. Devuelve su id. */
export async function createWebCashOrder(): Promise<string> {
  const menu: { products: { id: string; nombre: string }[] }[] = await must("/api/catalog/menu");
  const product = menu.flatMap((category) => category.products).find((p) => p.nombre === "RYVA Crispy Chicken")!;
  const order = await must("/api/orders/orders", {
    method: "POST",
    body: {
      origen: "WEB",
      payment_method: "CASH",
      idempotency_key: randomUUID(),
      items: [{ product_id: product.id, cantidad: 1 }],
    },
  });
  return order.id;
}

export async function rejectPayment(paymentId: string): Promise<void> {
  await must(`/api/admin/payments/${paymentId}/reject`, { method: "POST", token: adminToken() });
}

export async function trackingStatus(orderId: string, orderToken: string): Promise<number> {
  return (await call(`/api/orders/orders/${orderId}`, { orderToken })).status;
}
