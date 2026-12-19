import { lazy, Suspense, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useInView } from "framer-motion";
import type { Print } from "../types";
import { mediaUrl } from "../api/client";
import { StatusBadge } from "./StatusBadge";
import { ErrorBoundary } from "./ErrorBoundary";
import { formatDate, formatDuration, formatGrams } from "../utils/format";

const StlViewer = lazy(() => import("./StlViewer").then((m) => ({ default: m.StlViewer })));

export function PrintCard({ print }: { print: Print }) {
  const ref = useRef<HTMLAnchorElement>(null);
  // Browsers allow ~16 WebGL canvases: only mount the 3D preview of cards on screen.
  const inView = useInView(ref, { margin: "100px" });
  const [hovered, setHovered] = useState(false);
  const stl = mediaUrl(print.stlKey);
  const photo = mediaUrl(print.renderKey) ?? mediaUrl(print.bedPhotoKey) ?? mediaUrl(print.photos?.[print.photos.length - 1]);
  const image = photo ? <img src={photo} alt="" loading="lazy" /> : <span className="print-card-empty">sem foto</span>;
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
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <div className="print-card-cover">
        {stl ? (
          inView && (
            <ErrorBoundary fallback={image}>
              <Suspense fallback={null}>
                <StlViewer url={stl} interactive={false} autoRotate={hovered} className="print-card-canvas" />
              </Suspense>
            </ErrorBoundary>
          )
        ) : (
          image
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
