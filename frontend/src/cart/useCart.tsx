/** Carrito compartido entre menú y checkout; sobrevive a recargas de la pestaña. */

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { addLine, emptyCart, removeLine, setQuantity, type Cart, type CartLine } from "./cartModel";

export const CART_KEY = "ryva.cart";

export type CartApi = {
  cart: Cart;
  add(line: CartLine): void;
  setQuantity(lineId: string, cantidad: number): void;
  remove(lineId: string): void;
  clear(): void;
};

const CartContext = createContext<CartApi | null>(null);

function loadCart(): Cart {
  try {
    const parsed: unknown = JSON.parse(sessionStorage.getItem(CART_KEY) ?? "null");
    if (parsed && typeof parsed === "object" && Array.isArray((parsed as Cart).lines)) return parsed as Cart;
  } catch {
    // Carrito corrupto: se empieza de cero.
  }
  return emptyCart;
}

export function CartProvider({ children }: { children: ReactNode }) {
  const [cart, setCart] = useState<Cart>(loadCart);

  useEffect(() => {
    sessionStorage.setItem(CART_KEY, JSON.stringify(cart));
  }, [cart]);

  const add = useCallback((line: CartLine) => setCart((c) => addLine(c, line)), []);
  const setQty = useCallback((id: string, n: number) => setCart((c) => setQuantity(c, id, n)), []);
  const remove = useCallback((id: string) => setCart((c) => removeLine(c, id)), []);
  const clear = useCallback(() => setCart(emptyCart), []);

  const value = useMemo(
    () => ({ cart, add, setQuantity: setQty, remove, clear }),
    [cart, add, setQty, remove, clear],
  );
  return <CartContext.Provider value={value}>{children}</CartContext.Provider>;
}

export function useCart(): CartApi {
  const ctx = useContext(CartContext);
  if (!ctx) throw new Error("useCart fuera de <CartProvider>");
  return ctx;
}
