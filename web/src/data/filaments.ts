import type { Print } from "../types";

/** One item of GET /filaments. */
export interface Filament {
  id: string;
  material: string;
  color: string;
  hex: string;
  brand?: string;
  /** Full spool, null when unknown. */
  spoolGrams?: number | null;
  /** null = nobody has said how much there is. Not the same as zero. */
  remainingGrams?: number | null;
  /** The amount was estimated, not weighed. */
  estimated?: boolean;
  /** Little left, nobody knows how many grams. */
  low?: boolean;
  /** false = this spool is over. */
  active?: boolean;
  note?: string;
  /** Reais paid for the spool, null when unknown. */
  price?: number | null;
  buyUrl?: string;
}

const COLORS: Record<string, string> = {
  branco: "#F2F2EE",
  preto: "#26272a",
  cinza: "#8d9296",
  vermelho: "#d3302c",
  amarelo: "#f2c018",
};
export const NEUTRAL = "#b7b1a6";

const plain = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

/** The API links pieces to filaments. Until it does, read material and color from the title or notes. */
export function filamentIdOf(p: Print): string | undefined {
  if (p.filamentId !== undefined) return p.filamentId ?? undefined;
  for (const text of [p.title, p.material, p.description]) {
    const m = plain(text ?? "").match(/\b(pla|petg)\s+(branco|preto|cinza|vermelho|amarelo)\b/);
    if (m) return `fil-${m[1]}-${m[2]}`;
  }
  return undefined;
}

/** Grams a print used so far: one that is running or stopped early counts by its progress, like the API does. */
export function gramsUsed(p: Print): number {
  const grams = p.filamentGrams ?? 0;
  return p.status === "completed" ? grams : (grams * (p.progressPercent ?? 0)) / 100;
}

/** Filaments that show up in the history, for when there is no stock list to read. */
export function filamentsFromHistory(prints: Print[]): Filament[] {
  const ids = new Set(prints.map(filamentIdOf).filter((id): id is string => !!id));
  return [...ids].map((id) => {
    const [, material = "", color = ""] = id.split("-");
    return {
      id,
      material: material.toUpperCase(),
      color: color.charAt(0).toUpperCase() + color.slice(1),
      hex: COLORS[color] ?? NEUTRAL,
    };
  });
}

/** Colors come from outside: only a plain #rrggbb goes into a style. */
export const safeHex = (hex?: string) => (hex && /^#[0-9a-f]{6}$/i.test(hex) ? hex : NEUTRAL);

export function colorOf(p: Print, filaments: Filament[]): string {
  const id = filamentIdOf(p);
  return safeHex(filaments.find((f) => f.id === id)?.hex);
}

export const filamentName = (f: Filament) => `${f.material} ${f.color.toLowerCase()}`.trim();
