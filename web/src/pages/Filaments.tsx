import { useEffect } from "react";
import { Link } from "react-router-dom";
import { usePrints } from "../api/usePrints";
import { filamentIdOf, filamentName, type Filament } from "../data/filaments";
import type { Print } from "../types";
import { Model } from "../components/Model";
import { Spool } from "../components/Spool";
import { cleanTitle, formatGrams } from "../utils/format";

const LOW_GRAMS = 100;

function Row({ filament: f, prints }: { filament: Filament; prints: Print[] }) {
  const mine = prints.filter((p) => filamentIdOf(p) === f.id);
  const done = mine.filter((p) => p.status === "completed");
  const used = Math.round(mine.reduce((sum, p) => sum + (p.filamentGrams ?? 0), 0));
  const left = f.remainingGrams;
  const latest = done.slice(0, 3);
  return (
    <section className="filament">
      <Spool filament={f} />
      <div>
        <h2>{filamentName(f)}</h2>
        {f.brand && <p>{f.buyUrl ? <a href={f.buyUrl} target="_blank" rel="noreferrer">{f.brand}, comprar de novo</a> : f.brand}</p>}
        {f.note && <p>{f.note}</p>}
      </div>
      <dl>
        <div>
          <dt>Resta no rolo</dt>
          <dd className={left != null && left < LOW_GRAMS ? "low" : undefined}>
            {left == null && f.active !== false ? <small>Ainda não informado</small> : left == null || left <= 0 || f.active === false ? "Acabou" : `${f.estimated ? "cerca de " : ""}${formatGrams(Math.round(left))}`}
          </dd>
        </div>
        <div><dt>Já usado</dt><dd>{used ? formatGrams(used) : "0 g"}</dd></div>
        <div>
          <dt>Peças</dt>
          <dd>{done.length ? <Link to={`/?filamento=${f.id}`}>{done.length}</Link> : 0}</dd>
        </div>
      </dl>
      <div className="made">
        {latest.map((p) => (
          <Link key={p.id} to={`/impressoes/${p.id}`} aria-label={cleanTitle(p.title)} title={cleanTitle(p.title)}><Model print={p} /></Link>
        ))}
      </div>
    </section>
  );
}

export function Filaments() {
  const { prints, filaments, error } = usePrints();
  useEffect(() => {
    document.title = "Filamentos, 3D Vitor Soller";
  }, []);
  if (!prints) return <p className="empty">{error ? "Não deu para carregar os filamentos agora." : "Carregando…"}</p>;
  const usage = (f: Filament) => prints.reduce((sum, p) => sum + (filamentIdOf(p) === f.id ? (p.filamentGrams ?? 0) : 0), 0);
  return (
    <>
      <h1 className="title">Filamentos</h1>
      {[...filaments].sort((a, b) => usage(b) - usage(a)).map((f) => <Row key={f.id} filament={f} prints={prints} />)}
    </>
  );
}
