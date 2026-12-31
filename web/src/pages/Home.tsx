import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { usePrints } from "../api/usePrints";
import { mediaUrl } from "../api/client";
import type { Print } from "../types";
import { filamentIdOf, filamentName, safeHex } from "../data/filaments";
import { Carousel } from "../components/Carousel";
import { FilamentCard } from "../components/FilamentCard";
import { PrintCard } from "../components/PrintCard";
import { Model } from "../components/Model";
import { cleanTitle, formatGrams } from "../utils/format";

const isPiece = (p: Print) => (p.category ?? "print") === "print";
const wentWrong = (p: Print) => p.status === "failed" || p.status === "cancelled";
const normalize = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

function Printing({ print }: { print: Print }) {
  const { filaments } = usePrints();
  const live = mediaUrl(print.photos?.[print.photos.length - 1]);
  const filament = filaments.find((f) => f.id === filamentIdOf(print));
  const percent = Math.round(print.progressPercent ?? 0);
  const facts = [
    filament ? filamentName(filament) : print.material,
    print.filamentGrams && formatGrams(print.filamentGrams),
    print.nozzleTemp != null && `bico ${print.nozzleTemp.toFixed(0)} °C`,
    print.bedTemp != null && `mesa ${print.bedTemp.toFixed(0)} °C`,
  ].filter(Boolean);
  return (
    <Link to={`/impressoes/${print.id}`} className="printing">
      {live ? <img src={live} alt="Câmera da impressora" /> : <Model print={print} />}
      <div>
        <p>{print.status === "paused" ? "Pausada" : "Imprimindo agora"}</p>
        <h1>{cleanTitle(print.title)}</h1>
        <div className="progress" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} aria-label="Progresso">
          <b>{percent}%</b>
          <i style={{ width: `${percent}%` }} />
        </div>
        <p>{facts.join(", ")}</p>
      </div>
    </Link>
  );
}

export function Home() {
  const { prints, sets, filaments, error } = usePrints();
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState("");
  const chosen = params.get("filamento");
  const failures = params.has("falhas");

  const pieces = prints?.filter(isPiece) ?? [];
  const running = pieces.filter((p) => p.status === "printing" || p.status === "paused");

  useEffect(() => {
    document.title = running.length ? "Imprimindo… 3D Vitor Soller" : "3D Vitor Soller";
  }, [running.length]);

  const set = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value === null) next.delete(key);
    else next.set(key, value);
    setParams(next, { replace: true, preventScrollReset: true });
  };
  const words = normalize(query).split(/\s+/).filter(Boolean);
  const shown = pieces.filter((p) => {
    if (running.includes(p) || wentWrong(p) !== failures) return false;
    if (chosen && filamentIdOf(p) !== chosen) return false;
    const text = normalize(`${p.title} ${p.description ?? ""} ${p.material ?? ""}`);
    return words.every((w) => text.includes(w));
  });
  // Pieces that fit together take one place in the grid, where the newest of them would be.
  const cards = [...new Set(shown.map((p) => sets.find((s) => s.parts?.some((part) => part.printId === p.id)) ?? p))];
  const used = filaments.filter((f) => pieces.some((p) => filamentIdOf(p) === f.id));

  return (
    <>
      {running.length ? (
        running.map((p) => <Printing key={p.id} print={p} />)
      ) : (
        <div className="hero">
          <h1>Coisas que saíram da minha impressora</h1>
          <Carousel />
        </div>
      )}

      {prints ? (
        <div id="pecas">
          <div className="filters">
            <div className="swatches" role="group" aria-label="Filtrar por filamento">
              {used.map((f) => (
                <button key={f.id} aria-pressed={chosen === f.id} onClick={() => set("filamento", chosen === f.id ? null : f.id)}>
                  <i style={{ background: safeHex(f.hex) }} />
                  {filamentName(f)}
                </button>
              ))}
            </div>
            <button aria-pressed={failures} onClick={() => set("falhas", failures ? null : "1")}>Não deram certo</button>
            <input id="busca" type="search" placeholder="Buscar peça" aria-label="Buscar peça" value={query} onChange={(e) => setQuery(e.target.value)} />
          </div>
          {cards.length ? (
            <div className="grid">{cards.map((p) => <PrintCard key={p.id} print={p} />)}</div>
          ) : (
            <p className="empty">Nenhuma peça com esse filtro.</p>
          )}
        </div>
      ) : (
        <p className="empty">{error ? "Não deu para carregar o histórico agora." : "Carregando…"}</p>
      )}

      {filaments.length > 0 && (
        <section className="shelf">
          <h2>Filamentos</h2>
          <div className="spools">
            {filaments.filter((f) => f.active !== false).map((f) => (
              <Link key={f.id} to="/filamentos"><FilamentCard filament={f} /></Link>
            ))}
          </div>
        </section>
      )}
    </>
  );
}
