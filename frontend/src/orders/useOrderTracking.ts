/** Sondeo del estado de un pedido público con su token de seguimiento. */

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../api/errors";
import { declareTransfer, getOrder, type PublicOrder } from "../api/orders";
import { trackingStore } from "./trackingStore";

export const POLL_MS = 10_000;
export const FINAL_STATES: ReadonlySet<string> = new Set(["DELIVERED", "REJECTED", "CANCELLED"]);

export type TrackingState = { status: "loading" } | { status: "gone" } | { status: "ready"; order: PublicOrder };

export function useOrderTracking(orderId: string) {
  const [initialToken] = useState(() => trackingStore.get(orderId));
  // Otra pestaña puede reemitir el token (reintento idempotente): se usa siempre el último conocido.
  const tokenRef = useRef<string | null>(initialToken);
  const [state, setState] = useState<TrackingState>(initialToken ? { status: "loading" } : { status: "gone" });
  // Fallo de red o 5xx: se avisa y se reintenta en el siguiente ciclo sin perder el token.
  const [offline, setOffline] = useState(false);
  const inFlight = useRef(false);
  const finished = useRef(false);

  const refresh = useCallback(async () => {
    if (!tokenRef.current || inFlight.current || finished.current) return;
    inFlight.current = true;
    try {
      // Como mucho un reintento: con el token que otra pestaña haya guardado mientras tanto.
      for (let attempt = 0; attempt < 2; attempt++) {
        const used: string = tokenRef.current!;
        try {
          const order = await getOrder(orderId, used);
          if (FINAL_STATES.has(order.estado)) finished.current = true;
          setState({ status: "ready", order });
          setOffline(false);
          return;
        } catch (err) {
          if (!(err instanceof ApiError && err.status === 404)) {
            setOffline(true);
            return;
          }
          const stored = trackingStore.get(orderId);
          if (stored && stored !== used) {
            tokenRef.current = stored;
            continue;
          }
          trackingStore.remove(orderId);
          finished.current = true;
          setState({ status: "gone" });
          return;
        }
      }
    } finally {
      inFlight.current = false;
    }
  }, [orderId]);

  useEffect(() => {
    if (!initialToken) return;
    void refresh();
    const id = setInterval(() => {
      if (finished.current) clearInterval(id);
      else void refresh();
    }, POLL_MS);
    return () => clearInterval(id);
  }, [initialToken, refresh]);

  const declare = useCallback(async () => {
    if (!tokenRef.current) return;
    await declareTransfer(orderId, tokenRef.current);
    await refresh();
  }, [orderId, refresh]);

  return { state, offline, declare };
}
