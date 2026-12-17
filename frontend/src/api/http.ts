/** Único punto de salida HTTP del frontend: mismo origen, JSON y errores tipados. */

import { apiErrorFrom, networkError } from "./errors";

export type ApiFetchOptions = {
  method?: string;
  body?: unknown;
  token?: string;
  orderToken?: string;
  signal?: AbortSignal;
  onUnauthorized?: () => void;
};

export function buildHeaders(opts: Pick<ApiFetchOptions, "token" | "orderToken"> & { json?: boolean }): Headers {
  const headers = new Headers({ Accept: "application/json" });
  if (opts.json) headers.set("Content-Type", "application/json");
  if (opts.token) headers.set("Authorization", `Bearer ${opts.token}`);
  if (opts.orderToken) headers.set("X-Order-Token", opts.orderToken);
  return headers;
}

function isAbort(err: unknown): boolean {
  // Por nombre: el DOMException puede venir de otro reino (jsdom / Node) y fallar `instanceof`.
  return typeof err === "object" && err !== null && (err as { name?: unknown }).name === "AbortError";
}

export async function apiFetch<T>(path: string, opts: ApiFetchOptions = {}): Promise<T> {
  const hasBody = opts.body !== undefined;
  let response: Response;
  try {
    response = await fetch(path, {
      method: opts.method ?? "GET",
      headers: buildHeaders({ token: opts.token, orderToken: opts.orderToken, json: hasBody }),
      body: hasBody ? JSON.stringify(opts.body) : undefined,
      signal: opts.signal,
    });
  } catch (err) {
    if (isAbort(err)) throw err;
    throw networkError();
  }

  if (!response.ok) {
    if (response.status === 401) opts.onUnauthorized?.();
    throw await apiErrorFrom(response);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
