import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { mediaUrl } from "../api/client";
import { usePrints } from "../api/usePrints";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { PrintCard } from "../components/PrintCard";
import type { ViewerPart } from "../components/StlViewer";
import { colorOf } from "../data/filaments";
import { cleanTitle } from "../utils/format";

const StlViewer = lazy(() => import("../components/StlViewer").then((m) => ({ default: m.StlViewer })));

/** Pieces that fit together, shown in place. The button takes them apart to show where they join. */
export function SetDetail() {
  const { id } = useParams<{ id: string }>();
  const { prints, sets, filaments, error } = usePrints();
  const [apart, setApart] = useState(false);
  const set = sets.find((s) => s.id === id);

  useEffect(() => {
    if (set) document.title = `${cleanTitle(set.title)}, 3D Vitor Soller`;
  }, [set]);

  // The list is read again every minute: keep the same parts while nothing changed, or the viewer starts over.
  const now = JSON.stringify(
    (set?.parts ?? []).map((part) => {
      const print = prints?.find((p) => p.id === part.printId);
      return { url: mediaUrl(part.key), out: part.out, color: print && colorOf(print, filaments) };
    }),
  );
  const parts = useMemo(() => JSON.parse(now) as ViewerPart[], [now]);

  if (!set) return <div className="empty">{error ? "Não deu para carregar agora." : prints ? "Conjunto não encontrado." : "Carregando…"}</div>;
  const members = prints?.filter((p) => set.parts?.some((part) => part.printId === p.id)) ?? [];

  return (
    <article className="detail">
      <div className="media">
        <ErrorBoundary fallback={<p className="empty">O modelo 3D não abriu.</p>}>
          <Suspense fallback={<div className="stl-viewer" />}>
            <StlViewer parts={parts} apart={apart} />
          </Suspense>
        </ErrorBoundary>
      </div>
      <div className="info">
        <Link to="/" className="back">Todas as peças</Link>
        <h1>{cleanTitle(set.title)}</h1>
        <p>{parts.length} peças que se encaixam. Separe para ver onde.</p>
        <button className="join" aria-pressed={apart} onClick={() => setApart(!apart)}>{apart ? "Juntar" : "Separar"}</button>
        <div className="members">{members.map((p) => <PrintCard key={p.id} print={p} />)}</div>
      </div>
    </article>
  );
}
