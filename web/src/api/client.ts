import type { Print } from "../types";
import type { Filament } from "../data/filaments";

const API_BASE = import.meta.env.VITE_API_BASE as string;

export async function fetchPrints(): Promise<Print[]> {
  const res = await fetch(`${API_BASE}/prints`);
  if (!res.ok) throw new Error(`Failed to load prints: ${res.status}`);
  const data = await res.json();
  return data.items as Print[];
}

/** null when there is no stock list to read: the caller falls back to the print history. */
export async function fetchFilaments(): Promise<Filament[] | null> {
  try {
    const res = await fetch(`${API_BASE}/filaments`);
    if (!res.ok) return null;
    const items = (await res.json()).items as Filament[];
    return items.length ? items : null;
  } catch {
    return null;
  }
}

export async function fetchPrint(id: string): Promise<Print> {
  const res = await fetch(`${API_BASE}/prints/${id}`);
  if (!res.ok) throw new Error(`Failed to load print ${id}: ${res.status}`);
  return (await res.json()) as Print;
}

export function mediaUrl(key?: string | null): string | undefined {
  if (!key) return undefined;
  const base = import.meta.env.VITE_MEDIA_BASE as string;
  return `${base}/${key}`;
}
