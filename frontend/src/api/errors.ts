/** Errores de la API: el backend responde siempre `{"detail", "code"}` (o la lista de validación de FastAPI). */

export type ApiErrorCode =
  | "invalid_credentials"
  | "authentication_required"
  | "password_change_required"
  | "forbidden"
  | "too_many_attempts"
  | "invalid_command"
  | "invalid_transition"
  | "payment_state_conflict"
  | "conflict"
  | "not_found"
  | "transfer_requires_admin"
  | "web_order_requires_admin"
  | "network"
  | "unknown";

const BACKEND_CODES: ReadonlySet<string> = new Set<ApiErrorCode>([
  "invalid_credentials",
  "authentication_required",
  "password_change_required",
  "forbidden",
  "too_many_attempts",
  "invalid_command",
  "invalid_transition",
  "payment_state_conflict",
  "conflict",
  "not_found",
  "transfer_requires_admin",
  "web_order_requires_admin",
]);

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: ApiErrorCode,
    readonly detail: string,
    readonly retryAfterSeconds?: number,
  ) {
    super(detail);
    this.name = "ApiError";
  }
}

type ErrorBody = { detail?: unknown; code?: unknown } | null;

function detailText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => (item && typeof item === "object" && "msg" in item ? String(item.msg) : String(item)))
      .join("; ");
  }
  return "";
}

function codeFor(status: number, body: ErrorBody): ApiErrorCode {
  const raw = body?.code;
  if (typeof raw === "string" && BACKEND_CODES.has(raw)) return raw as ApiErrorCode;
  if (status === 422 && Array.isArray(body?.detail)) return "invalid_command";
  if (status === 401) return "authentication_required";
  return "unknown";
}

function parseRetryAfter(value: string | null): number | undefined {
  if (value === null) return undefined;
  const seconds = Number.parseInt(value, 10);
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : undefined;
}

export async function apiErrorFrom(response: Response): Promise<ApiError> {
  let body: ErrorBody = null;
  try {
    body = (await response.json()) as ErrorBody;
  } catch {
    body = null;
  }
  const detail = detailText(body?.detail) || `Error ${response.status}`;
  return new ApiError(
    response.status,
    codeFor(response.status, body),
    detail,
    parseRetryAfter(response.headers.get("Retry-After")),
  );
}

export function networkError(): ApiError {
  return new ApiError(0, "network", "No hay conexión con el servidor");
}
