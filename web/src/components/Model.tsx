import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { Print } from "../types";
import { mediaUrl } from "../api/client";
import { usePrints } from "../api/usePrints";
import { colorOf, NEUTRAL, safeHex } from "../data/filaments";
import { ErrorBoundary } from "./ErrorBoundary";

const StlViewer = lazy(() => import("./StlViewer").then((m) => ({ default: m.StlViewer })));

/** Stills are white on transparent. This paints one in the filament's color, keeping the shading. */
function Tint({ id, hex }: { id: string; hex: string }) {
  const rgb = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const rows = rgb.map((c) => `${(0.1 + c * 0.9).toFixed(3)} 0 0 0 0`);
  return (
    <svg width="0" height="0" style={{ position: "absolute" }} aria-hidden>
      <filter id={id} colorInterpolationFilters="sRGB">
        <feColorMatrix values={`${rows.join(" ")} 0 0 0 1 0`} />
      </filter>
    </svg>
  );
}

export function Tints() {
  const { filaments } = usePrints();
  const colors = new Set([NEUTRAL, ...filaments.map((f) => safeHex(f.hex))]);
  return <>{[...colors].map((hex) => <Tint key={hex} id={`tint-${hex.slice(1)}`} hex={hex} />)}</>;
}

/** A piece in its real color: a still, and the live model (drag to spin) while `live`. */
export function Model({ print, live = false }: { print: Print; live?: boolean }) {
  const { filaments } = usePrints();
  const box = useRef<HTMLDivElement>(null);
  const [made, setMade] = useState<string>();
  const [failed, setFailed] = useState(false);
  const color = colorOf(print, filaments);
  const still = mediaUrl(print.thumbKey);
  const model = mediaUrl(print.previewKey ?? print.stlKey);
  const photo = mediaUrl(print.renderKey ?? print.bedPhotoKey ?? print.photos?.[0]);

  useEffect(() => {
    if (still || !model || !box.current) return;
    let gone = false;
    const seen = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        seen.disconnect();
        import("../utils/snapshot")
          .then((m) => m.snapshot(model))
          .then((src) => !gone && setMade(src))
          .catch(() => !gone && setFailed(true));
      },
      { rootMargin: "300px" },
    );
    seen.observe(box.current);
    return () => {
      gone = true;
      seen.disconnect();
    };
  }, [still, model]);

  const white = still ?? made;
  const image = white ? (
    <img src={white} alt="" loading="lazy" draggable={false} style={{ filter: `url(#tint-${color.slice(1)})` }} />
  ) : (!model || failed) && photo ? (
    <img src={photo} alt="" loading="lazy" draggable={false} className="photo" />
  ) : null;

  return (
    <div className="model" ref={box}>
      {live && model ? (
        <ErrorBoundary fallback={image}>
          <Suspense fallback={image}>
            <StlViewer url={model} color={color} interactive={false} rotatable autoRotate={false} />
          </Suspense>
        </ErrorBoundary>
      ) : (
        image ?? ((!model || failed) && <span>Sem modelo 3D</span>)
      )}
    </div>
  );
}
