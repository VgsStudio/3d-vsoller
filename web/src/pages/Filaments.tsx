import { useEffect } from "react";
import { Link } from "react-router-dom";
import { usePrints } from "../api/usePrints";
import { filamentIdOf, gramsUsed } from "../data/filaments";
import { FilamentCard } from "../components/FilamentCard";
import { formatGrams } from "../utils/format";

export function Filaments() {
  const { prints, filaments, error } = usePrints();
  useEffect(() => {
    document.title = "Filamentos, 3D Vitor Soller";
  }, []);
  if (!prints) return <p className="empty">{error ? "Não deu para carregar os filamentos agora." : "Carregando…"}</p>;

  const rows = filaments
    .map((f) => {
      const mine = prints.filter((p) => filamentIdOf(p) === f.id);
      return {
        f,
        used: Math.round(mine.reduce((sum, p) => sum + gramsUsed(p), 0)),
        pieces: mine.filter((p) => p.status === "completed").length,
      };
    })
    .sort((a, b) => Number(b.f.active !== false) - Number(a.f.active !== false) || b.used - a.used);

  return (
    <>
      <h1>Filamentos</h1>
      <div className="spools big">
        {rows.map(({ f, used, pieces }) => (
          <section key={f.id}>
            <FilamentCard filament={f} />
            {(f.brand || f.note) && <p>{[f.brand, f.note].filter(Boolean).join(", ")}</p>}
            {!!f.price && <p>R$ {Math.round(f.price).toLocaleString("pt-BR")} o rolo</p>}
            <p>
              {pieces > 0 ? (
                <Link to={`/?filamento=${f.id}#pecas`}>
                  {pieces} {pieces === 1 ? "peça" : "peças"}, {formatGrams(used)} usados
                </Link>
              ) : (
                "Nenhuma peça ainda"
              )}
            </p>
            {f.buyUrl && (
              <p>
                <a href={f.buyUrl} target="_blank" rel="noreferrer">Comprar outro{f.brand && ` da ${f.brand}`}</a>
              </p>
            )}
          </section>
        ))}
      </div>
    </>
  );
}
