/** Reintento de altas idempotentes: solo fallos transitorios (red o 5xx), nunca 4xx. */

import { ApiError } from "./errors";

export const RETRY_DELAYS_MS = [1000, 2000, 4000] as const;

export type Sleep = (ms: number) => Promise<void>;

export const realSleep: Sleep = (ms) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export function isTransient(err: unknown): boolean {
  return err instanceof ApiError && (err.code === "network" || err.status >= 500);
}

/** ¿Merece la pena conservar la clave para reintentar más tarde? Sí ante fallos transitorios, 408 y 429. */
export function isWorthResuming(err: unknown): boolean {
  return isTransient(err) || (err instanceof ApiError && (err.status === 408 || err.status === 429));
}

/** Un intento y hasta `delays.length` reintentos. `fn` debe reusar la misma clave de idempotencia. */
export async function retryTransient<T>(
  fn: () => Promise<T>,
  sleep: Sleep = realSleep,
  delays: readonly number[] = RETRY_DELAYS_MS,
): Promise<T> {
  for (let attempt = 0; ; attempt++) {
    try {
      return await fn();
    } catch (err) {
      if (!isTransient(err) || attempt >= delays.length) throw err;
      await sleep(delays[attempt]);
    }
  }
}
