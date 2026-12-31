import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { fetchPrint, mediaUrl } from "../api/client";
import type { Print } from "../types";
import { StatusBadge } from "../components/StatusBadge";
import { cleanTitle, formatDate, formatDuration, formatGrams } from "../utils/format";
import { colorOf, filamentIdOf, filamentName } from "../data/filaments";
import { usePrints } from "../api/usePrints";
import { ErrorBoundary } from "../components/ErrorBoundary";

// three.js is heavy (~1MB) — only the detail page needs it, and only when
// a print actually has an STL, so keep it out of the homepage's bundle.
const StlViewer = lazy(() => import("../components/StlViewer").then((m) => ({ default: m.StlViewer })));

// Keep the photo strip to a handful of representative shots instead of
// dumping every ~60s webcam snapshot from a long print — pick `max` evenly
// spaced across the sequence (always keeping the first and last).
function sampleMax<T>(items: T[], max: number): T[] {
  if (items.length <= max) return items;
  const step = (items.length - 1) / (max - 1);
  return Array.from({ length: max }, (_, i) => items[Math.round(i * step)]);
}

export function PrintDetail() {
  const { id } = useParams<{ id: string }>();
  const { filaments, sets } = usePrints();
  const [print, setPrint] = useState<Print | null>(null);
  const [notFound, setNotFound] = useState(false);

  useEffect(() => {
    if (!id) return;
    let cancelled = false;

    async function load() {
      try {
        const item = await fetchPrint(id!);
        if (!cancelled) setPrint(item);
      } catch {
        if (!cancelled) setNotFound(true);
      }
    }

    load();
    const interval = setInterval(load, 5000);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [id]);

  useEffect(() => {
    if (print) document.title = `${cleanTitle(print.title)}, 3D Vitor Soller`;
  }, [print]);

  const stlUrl = mediaUrl(print?.previewKey ?? print?.stlKey);
  const color = print ? colorOf(print, filaments) : "";
  const viewer = useMemo(() => (stlUrl ? [{ url: stlUrl, color }] : []), [stlUrl, color]);

  if (notFound) return <div className="empty">Impressão não encontrada.</div>;
  if (!print) return <div className="empty">Carregando…</div>;

  const render = stlUrl ? undefined : mediaUrl(print.renderKey);
  const bedPhoto = mediaUrl(print.bedPhotoKey);
  const photos = (print.photos ?? []).map((key) => mediaUrl(key)).filter(Boolean) as string[];
  const allPhotos = sampleMax([render, bedPhoto, ...photos].filter(Boolean) as string[], 6);
  const filament = filaments.find((f) => f.id === filamentIdOf(print));
  const set = sets.find((one) => one.parts?.some((part) => part.printId === print.id));
  const s = print.settings ?? {};
  const details: [string, string | null | undefined | false | 0][] = [
    ["Material", !filament && print.material],
    ["Peso", print.filamentGrams ? formatGrams(print.filamentGrams) : null],
    ["Duração", print.durationSeconds ? formatDuration(print.durationSeconds) : null],
    ["Medidas", print.dimensions],
    ["Altura da camada", s.layerHeight && `${s.layerHeight.toLocaleString("pt-BR")} mm`],
    ["Camadas", s.layers && String(s.layers)],
    ["Bico", s.nozzle && `${s.nozzle} °C`],
    ["Mesa", s.bed && `${s.bed} °C`],
    ["Preenchimento", s.infill && `${s.infill}%`],
    ["Paredes", s.walls && String(s.walls)],
    ["Suporte", s.supports === undefined ? null : s.supports ? "Sim" : "Não"],
    ["Data", formatDate(print.finishedAt ?? print.startedAt ?? print.createdAt)],
    ["Impressora", print.printer],
  ];

  return (
    <article className="detail">
      <div className="media">
        {stlUrl && (
          <ErrorBoundary fallback={<p className="empty">O modelo 3D não abriu. Dá para baixar o STL.</p>}>
            <Suspense fallback={<div className="stl-viewer" />}>
              <StlViewer parts={viewer} />
            </Suspense>
          </ErrorBoundary>
        )}
        {allPhotos.length > 0 && (
          <div className={stlUrl ? "photos" : "photos wide"}>
            {allPhotos.map((src) => (
              <a key={src} href={src}><img src={src} alt={`Foto de ${cleanTitle(print.title)}`} loading="lazy" /></a>
            ))}
          </div>
        )}
      </div>

      <div className="info">
        <Link to="/" className="back">Todas as peças</Link>
        <h1>{cleanTitle(print.title)}</h1>
        {print.status !== "completed" && <StatusBadge status={print.status} />}
        {print.status === "printing" && (
          <div className="progress">
            <i style={{ width: `${print.progressPercent ?? 0}%` }} />
            <b>{Math.round(print.progressPercent ?? 0)}%</b>
          </div>
        )}
        {print.description && <p>{print.description}</p>}
        <dl>
          {filament && (
            <div>
              <dt>Filamento</dt>
              <dd><Link to="/filamentos"><i className="dot" style={{ background: filament.hex }} />{filamentName(filament)}</Link></dd>
            </div>
          )}
          {set && (
            <div>
              <dt>Conjunto</dt>
              <dd><Link to={`/conjuntos/${set.id}`} className="link">{cleanTitle(set.title)}</Link></dd>
            </div>
          )}
          {details.map(([label, value]) => !!value && <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
        </dl>
        {(print.stlKey || print.gcodeKey) && (
          <p className="files">
            {print.stlKey && <a href={mediaUrl(print.stlKey)}>Baixar STL</a>}
            {print.gcodeKey && <a href={mediaUrl(print.gcodeKey)}>Baixar G-code</a>}
          </p>
        )}
      </div>
    </article>
  );
}
