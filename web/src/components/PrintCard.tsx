import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import type { Print } from "../types";
import { StatusBadge } from "./StatusBadge";
import { Model } from "./Model";
import { cleanTitle, formatDuration, formatGrams } from "../utils/format";

export function PrintCard({ print }: { print: Print }) {
  const press = useRef<[number, number]>([0, 0]);
  const [hovered, setHovered] = useState(false);
  const meta = [
    print.filamentGrams ? formatGrams(print.filamentGrams) : null,
    print.durationSeconds ? formatDuration(print.durationSeconds) : null,
  ].filter(Boolean);

  return (
    <Link
      to={`/impressoes/${print.id}`}
      className="card"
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
      <Model print={print} live={hovered} />
      <h3>{cleanTitle(print.title)}</h3>
      <p>{print.status === "completed" ? meta.join(", ") : <StatusBadge status={print.status} />}</p>
    </Link>
  );
}
