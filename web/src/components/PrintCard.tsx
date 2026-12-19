import { lazy, Suspense, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useInView } from "framer-motion";
import type { Print } from "../types";
import { mediaUrl } from "../api/client";
import { StatusBadge } from "./StatusBadge";
import { ErrorBoundary } from "./ErrorBoundary";
import { formatDate, formatDuration, formatGrams } from "../utils/format";

const StlViewer = lazy(() => import("./StlViewer").then((m) => ({ default: m.StlViewer })));

/** Every card shows the 3D model: a still by default, the live one (drag to spin) under the mouse.
 * Browsers allow ~16 WebGL canvases, so the whole grid can't be live at once. */
export function PrintCard({ print }: { print: Print }) {
  const ref = useRef<HTMLAnchorElement>(null);
  const press = useRef<[number, number]>([0, 0]);
  const inView = useInView(ref);
  const [hovered, setHovered] = useState(false);
  const model = mediaUrl(print.previewKey ?? print.stlKey);
  const still = mediaUrl(print.thumbKey);
  const live = model && (hovered || (!still && inView));
  const fallback = still ? null : <span className="print-card-empty">sem modelo 3D</span>;
  const meta = [
    print.durationSeconds ? formatDuration(print.durationSeconds) : null,
    print.material,
    print.filamentGrams ? formatGrams(print.filamentGrams) : null,
  ].filter(Boolean);

  return (
    <Link
      ref={ref}
      to={`/impressoes/${print.id}`}
      className="print-card"
      draggable={false}
      onPointerEnter={(e) => setHovered(e.pointerType === "mouse")}
      onPointerLeave={() => setHovered(false)}
      onPointerDownCapture={(e) => (press.current = [e.clientX, e.clientY])}
      onClick={(e) => {
        // Spinning the model must not open the page. Keyboard clicks have detail 0.
        const [x, y] = press.current;
        if (e.detail && Math.hypot(e.clientX - x, e.clientY - y) > 5) e.preventDefault();
      }}
    >
      <div className="print-card-cover">
        {still && <img src={still} alt="" loading="lazy" draggable={false} />}
        {live ? (
          <ErrorBoundary fallback={fallback}>
            <Suspense fallback={null}>
              <StlViewer url={model} interactive={false} rotatable={hovered} autoRotate={false} className="print-card-canvas" />
            </Suspense>
          </ErrorBoundary>
        ) : (
          !model && fallback
        )}
      </div>
      <div className="print-card-body">
        <h3>{print.title}</h3>
        <span>{formatDate(print.finishedAt ?? print.startedAt ?? print.createdAt)}</span>
        <span>{meta.join(" · ")}</span>
        {print.status !== "completed" && <StatusBadge status={print.status} />}
      </div>
    </Link>
  );
}
