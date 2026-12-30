import { useEffect, useLayoutEffect, useRef, useState } from "react";
import group from "../assets/grupo.webp";
import figures from "../assets/figuras.webp";
import useful from "../assets/uteis.webp";

// Made with nuvem/estudio_grupo.py, all 2000 x 840, with the edges already faded.
const SCENES = [
  { src: group, alt: "Suporte, caixa, cavalo, urso de gorro, jaqueta amarela e Cristo Redentor impressos em 3D" },
  { src: figures, alt: "Nossa Senhora Aparecida, corvo, fantasminha Kiro, ganso e barquinho impressos em 3D" },
  { src: useful, alt: "Pegada de escalada, suporte de controle, copo, gancho e chaveiros impressos em 3D" },
];

/** The studio table, longer than the screen: swipe it, or use the arrows. */
export function Carousel() {
  const track = useRef<HTMLDivElement>(null);
  const [current, setCurrent] = useState(0);

  const show = (index: number, behavior: ScrollBehavior = "auto") => {
    const el = track.current;
    const scene = el?.children[index] as HTMLElement | undefined;
    if (el && scene) el.scrollTo({ left: scene.offsetLeft + (scene.offsetWidth - el.clientWidth) / 2, behavior });
  };
  // On a phone a scene is wider than the screen: open on its middle, not on its left edge.
  useLayoutEffect(() => show(0, "instant"), []);
  // Decode every scene ahead of time, so none of them holds up the first swipe.
  useEffect(() => {
    track.current?.querySelectorAll("img").forEach((img) => void img.decode().catch(() => undefined));
  }, []);

  const onScroll = () => {
    const el = track.current;
    if (!el) return;
    const middle = el.scrollLeft + el.clientWidth / 2;
    const index = Math.floor(middle / (el.scrollWidth / SCENES.length));
    setCurrent(Math.min(SCENES.length - 1, Math.max(0, index)));
  };

  return (
    <section aria-label="Peças em destaque" aria-roledescription="carrossel">
      <div className="track" ref={track} onScroll={onScroll} tabIndex={0} role="group" aria-label="Cenas, role para o lado">
        {SCENES.map((s, i) => (
          <div key={s.src} className="scene">
            <img src={s.src} alt={s.alt} width="2000" height="840" fetchPriority={i ? "low" : "high"} draggable={false} />
          </div>
        ))}
      </div>
      <div className="steps">
        <button aria-label="Cena anterior" disabled={current === 0} onClick={() => show(current - 1)}>←</button>
        {SCENES.map((s, i) => (
          <button key={s.src} className="step" aria-label={`Cena ${i + 1} de ${SCENES.length}`} aria-current={i === current || undefined} onClick={() => show(i)} />
        ))}
        <button aria-label="Próxima cena" disabled={current === SCENES.length - 1} onClick={() => show(current + 1)}>→</button>
      </div>
    </section>
  );
}
