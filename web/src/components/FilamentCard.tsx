import type { Filament } from "../data/filaments";
import { filamentName } from "../data/filaments";
import { filamentMeters, formatGrams } from "../utils/format";
import { Spool } from "./Spool";

const LOW_GRAMS = 100;

export function FilamentCard({ filament: f }: { filament: Filament }) {
  const left = f.active === false ? 0 : f.remainingGrams;
  const meters = left == null ? null : filamentMeters(left, f.material);
  return (
    <>
      <Spool filament={f} />
      <h3>{filamentName(f)}</h3>
      {left == null ? (
        <p className={f.low ? "low" : undefined}>{f.low ? "Resta pouco" : "Quantidade não informada"}</p>
      ) : left <= 0 ? (
        <p className="low">Acabou</p>
      ) : (
        <p className={left < LOW_GRAMS ? "low" : undefined}>
          {f.estimated && "Cerca de "}
          {formatGrams(Math.round(left))}
          {meters != null && ` (${Math.round(meters).toLocaleString("pt-BR")} m)`} no rolo
        </p>
      )}
    </>
  );
}
