/** Sondeo del estado de un pedido público con su token de seguimiento. */

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../api/errors";
import { declareTransfer, getOrder, type PublicOrder } from "../api/orders";
import { trackingStore } from "./trackingStore";

export const POLL_MS = 10_000;
export const FINAL_STATES: ReadonlySet<string> = new Set(["DELIVERED", "REJECTED", "CANCELLED"]);

export type TrackingState = { status: "loading" } | { status: "gone" } | { status: "ready"; order: PublicOrder };

export function useOrderTracking(orderId: string) {
  const [token] = useState(() => trackingStore.get(orderId));
  const [state, setState] = useState<TrackingState>(token ? { status: "loading" } : { status: "gone" });
  // Fallo de red o 5xx: se avisa y se reintenta en el siguiente ciclo sin perder el token.
  const [offline, setOffline] = useState(false);
  const inFlight = useRef(false);
  const finished = useRef(false);

  const refresh = useCallback(async () => {
    if (!token || inFlight.current || finished.current) return;
    inFlight.current = true;
    try {
      const order = await getOrder(orderId, token);
      if (FINAL_STATES.has(order.estado)) finished.current = true;
      setState({ status: "ready", order });
      setOffline(false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        trackingStore.remove(orderId);
        finished.current = true;
        setState({ status: "gone" });
      } else {
        setOffline(true);
      }
    } finally {
      inFlight.current = false;
    }
  }, [orderId, token]);

  useEffect(() => {
    if (!token) return;
    void refresh();
    const id = setInterval(() => {
      if (finished.current) clearInterval(id);
      else void refresh();
    }, POLL_MS);
    return () => clearInterval(id);
  }, [token, refresh]);

  const declare = useCallback(async () => {
    if (!token) return;
    await declareTransfer(orderId, token);
    await refresh();
  }, [orderId, token, refresh]);

  return { state, offline, declare };
}
