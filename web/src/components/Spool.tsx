import { safeHex, type Filament } from "../data/filaments";

const ROLLS = `${import.meta.env.BASE_URL}rolos`;

/** A photo-real spool at the nearest tenth of what is left. The image has white filament, and the mask paints it. */
export function Spool({ filament: f }: { filament: Filament }) {
  const left = f.active === false ? 0 : f.remainingGrams == null ? (f.low ? 0.1 : 1) : f.remainingGrams / (f.spoolGrams || 1000);
  const level = left <= 0 ? 0 : Math.max(1, Math.min(10, Math.round(left * 10)));
  const mask = `url(${ROLLS}/${level}m.webp) center / contain`;
  return (
    <div className="spool">
      <img src={`${ROLLS}/${level}.webp`} alt="" loading="lazy" />
      <i style={{ background: level ? safeHex(f.hex) : "#26272a", mask, WebkitMask: mask }} />
    </div>
  );
}
