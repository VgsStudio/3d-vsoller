import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { usePrints } from "../api/usePrints";
import { mediaUrl } from "../api/client";
import type { Print } from "../types";
import { filamentIdOf, filamentName } from "../data/filaments";
import { PrintCard } from "../components/PrintCard";
import { Model } from "../components/Model";
import { cleanTitle, formatDate, formatDuration, formatGrams } from "../utils/format";

const isPiece = (p: Print) => (p.category ?? "print") === "print";
const wentWrong = (p: Print) => p.status === "failed" || p.status === "cancelled";
const normalize = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

function Hero({ print }: { print: Print }) {
  const { filaments } = usePrints();
  const running = print.status === "printing" || print.status === "paused";
  const live = running ? mediaUrl(print.photos?.[print.photos.length - 1]) : undefined;
  const filament = filaments.find((f) => f.id === filamentIdOf(print));
  const percent = Math.round(print.progressPercent ?? 0);
  const facts = [
    filament ? filamentName(filament) : print.material,
    print.filamentGrams && formatGrams(print.filamentGrams),
    !running && print.durationSeconds && formatDuration(print.durationSeconds),
    running && print.nozzleTemp != null && `bico ${print.nozzleTemp.toFixed(0)} °C`,
    running && print.bedTemp != null && `mesa ${print.bedTemp.toFixed(0)} °C`,
  ].filter(Boolean);

  return (
    <Link to={`/impressoes/${print.id}`} className="hero">
      {live ? <div className="model"><img src={live} alt="Câmera da impressora" className="photo" /></div> : <Model print={print} />}
      <div>
        <p>{print.status === "paused" ? "Pausada" : running ? "Imprimindo agora" : `Última peça, ${formatDate(print.finishedAt ?? print.createdAt)}`}</p>
        <h1>{cleanTitle(print.title)}</h1>
        {running && (
          <div className="progress" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} aria-label="Progresso">
            <i style={{ width: `${percent}%`, background: filament?.hex }} />
            <b>{percent}%</b>
          </div>
        )}
        <p>{facts.join(", ")}</p>
      </div>
    </Link>
  );
}

export function Home() {
  const { prints, filaments, error } = usePrints();
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState("");
  const chosen = params.get("filamento");
  const failures = params.has("falhas");

  const pieces = prints?.filter(isPiece) ?? [];
  const running = pieces.filter((p) => p.status === "printing" || p.status === "paused");
  const heroes = running.length ? running : pieces.filter((p) => p.status === "completed").slice(0, 1);

  useEffect(() => {
    document.title = running.length ? "Imprimindo… 3D Vitor Soller" : "3D Vitor Soller";
  }, [running.length]);

  if (!prints) return <p className="empty">{error ? "Não deu para carregar o histórico agora." : "Carregando…"}</p>;

  const set = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value === null) next.delete(key);
    else next.set(key, value);
    setParams(next, { replace: true, preventScrollReset: true });
  };
  const words = normalize(query).split(/\s+/).filter(Boolean);
  const filtering = !!chosen || failures || words.length > 0;
  const shown = pieces.filter((p) => {
    if (running.includes(p) || (!filtering && heroes.includes(p)) || wentWrong(p) !== failures) return false;
    if (chosen && filamentIdOf(p) !== chosen) return false;
    const text = normalize(`${p.title} ${p.description ?? ""} ${p.material ?? ""}`);
    return words.every((w) => text.includes(w));
  });
  const used = filaments.filter((f) => pieces.some((p) => filamentIdOf(p) === f.id));

  return (
    <>
      {heroes.map((p) => <Hero key={p.id} print={p} />)}

      <div className="filters">
        <div className="swatches" role="group" aria-label="Filtrar por filamento">
          {used.map((f) => (
            <button
              key={f.id}
              title={filamentName(f)}
              aria-label={filamentName(f)}
              aria-pressed={chosen === f.id}
              onClick={() => set("filamento", chosen === f.id ? null : f.id)}
            >
              <i style={{ background: f.hex }} />
              <span>{filamentName(f)}</span>
            </button>
          ))}
        </div>
        <button className="toggle" aria-pressed={failures} onClick={() => set("falhas", failures ? null : "1")}>
          Não deram certo
        </button>
        <input id="busca" type="search" placeholder="Buscar" aria-label="Buscar peças" value={query} onChange={(e) => setQuery(e.target.value)} />
      </div>

      {shown.length ? (
        <div className="grid">{shown.map((p) => <PrintCard key={p.id} print={p} />)}</div>
      ) : (
        <p className="empty">Nenhuma peça com esse filtro.</p>
      )}
    </>
  );
}
