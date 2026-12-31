import { Link } from "react-router-dom";
import type { Print } from "../types";
import { usePrints } from "../api/usePrints";
import { filamentIdOf, filamentName } from "../data/filaments";
import { StatusBadge } from "./StatusBadge";
import { Model } from "./Model";
import { cleanTitle, formatGrams } from "../utils/format";

export function PrintCard({ print }: { print: Print }) {
  const { filaments } = usePrints();
  if (print.parts) {
    return (
      <Link to={`/conjuntos/${print.id}`} className="card">
        <Model print={print} />
        <h3>{cleanTitle(print.title)}</h3>
        <p>{print.parts.length} peças que se encaixam</p>
      </Link>
    );
  }
  const filament = filaments.find((f) => f.id === filamentIdOf(print));
  const meta = [filament ? filamentName(filament) : print.material, print.filamentGrams && formatGrams(print.filamentGrams)].filter(Boolean);
  return (
    <Link to={`/impressoes/${print.id}`} className="card">
      <Model print={print} />
      <h3>{cleanTitle(print.title)}</h3>
      <p>{print.status === "completed" ? meta.join(", ") : <StatusBadge status={print.status} />}</p>
    </Link>
  );
}
