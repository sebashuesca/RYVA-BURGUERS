/** Cliente HTTP del menú público. Los precios llegan como decimales en texto ("8.50"). */

import { apiFetch } from "./http";

export type Modifier = { id: string; nombre: string; precio_extra: string };

export type ModifierGroup = {
  id: string;
  nombre: string;
  minimo: number;
  maximo: number;
  modifiers: Modifier[];
};

export type Product = {
  id: string;
  nombre: string;
  precio: string;
  disponible: boolean;
  modifier_groups: ModifierGroup[];
};

export type Category = { id: string; nombre: string; orden: number; products: Product[] };

export function fetchMenu(signal?: AbortSignal): Promise<Category[]> {
  return apiFetch<Category[]>("/api/catalog/menu", { signal });
}
