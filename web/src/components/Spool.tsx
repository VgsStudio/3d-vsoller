import { safeHex, type Filament } from "../data/filaments";

const HUB = 30;
const FULL = 88;

/** A spool seen from the front. The wound part shrinks with what is left, like the real one. */
export function Spool({ filament: f }: { filament: Filament }) {
  const known = f.remainingGrams != null;
  const left = known ? Math.max(0, Math.min(1, f.remainingGrams! / (f.spoolGrams || 1000))) : 1;
  const edge = Math.sqrt(HUB ** 2 + left * (FULL ** 2 - HUB ** 2));
  const dark = parseInt(safeHex(f.hex).slice(3, 5), 16) < 60;
  const rings = Array.from({ length: Math.floor((edge - HUB) / 5) }, (_, i) => HUB + 5 * (i + 1));
  return (
    <svg className="spool" viewBox="0 0 200 200" aria-hidden>
      <circle cx="100" cy="100" r="96" className="flange" />
      <circle cx="100" cy="100" r={edge} fill={safeHex(f.hex)} />
      {rings.map((r) => (
        <circle key={r} cx="100" cy="100" r={r} fill="none" stroke={dark ? "#fff" : "#000"} strokeOpacity=".09" />
      ))}
      <path d={`M100 100L${100 - edge * 0.94} ${100 - edge * 0.34}A${edge} ${edge} 0 0 1 ${100 - edge * 0.34} ${100 - edge * 0.94}Z`} fill="#fff" opacity=".13" />
      <circle cx="100" cy="100" r={HUB} className="hub" />
      <circle cx="100" cy="100" r="13" className="hole" />
    </svg>
  );
}
