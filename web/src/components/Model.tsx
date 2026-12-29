import { useEffect, useRef, useState } from "react";
import type { Print } from "../types";
import { mediaUrl } from "../api/client";
import { usePrints } from "../api/usePrints";
import { colorOf } from "../data/filaments";

/** A piece on the studio table. New pieces have no studio still yet, so the browser draws a simpler one. */
export function Model({ print }: { print: Print }) {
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
          .then((m) => m.snapshot(model, color))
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
  }, [still, model, color]);

  const studio = still ?? made;
  return (
    <div className="model" ref={box}>
      {studio ? (
        <img src={studio} alt="" loading="lazy" />
      ) : (!model || failed) && photo ? (
        <img src={photo} alt="" loading="lazy" className="photo" />
      ) : (
        (!model || failed) && <span>Sem imagem</span>
      )}
    </div>
  );
}
