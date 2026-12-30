export function formatDuration(seconds?: number | null): string {
  if (!seconds) return "—";
  const h = Math.floor(seconds / 3600);
  const m = Math.round((seconds % 3600) / 60);
  if (h === 0) return `${m} min`;
  return `${h} h ${m.toString().padStart(2, "0")}`;
}

export function formatDate(value?: string | number | null): string {
  if (!value) return "—";
  const date = typeof value === "number" ? new Date(value * 1000) : new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString("pt-BR", { day: "2-digit", month: "short", year: "numeric" });
}

export function formatGrams(grams?: number | null): string {
  if (!grams) return "—";
  return `${grams.toLocaleString("pt-BR")} g`;
}

const DENSITY: Record<string, number> = { PLA: 1.24, PETG: 1.27 }; // g/cm3, as in scripts/pi_agent.py

/** Length of 1.75 mm filament, null for a material with unknown density. */
export function filamentMeters(grams: number, material: string): number | null {
  const density = DENSITY[material];
  return density ? grams / (density * Math.PI * 0.0875 ** 2) / 100 : null;
}

/** Color and material have their own place on screen, so drop them from file-name titles. */
export function cleanTitle(title: string): string {
  const cleaned = title
    .replace(/\(?\b(pla|petg)\b(\s+(branco|preto|cinza|vermelho|amarelo))?\)?/gi, "")
    .replace(/(\d)Mm\b/g, "$1mm")
    .replace(/\bEsp32\b/g, "ESP32")
    .replace(/\s+/g, " ")
    .replace(/[\s-]+$/, "")
    .trim();
  return cleaned || title;
}
