import { useEffect, useMemo, useState } from "react";
import { fetchPrints } from "../api/client";
import type { EntryCategory, Print } from "../types";
import { AboutStrip } from "../components/AboutStrip";
import { StatsStrip } from "../components/StatsStrip";
import { TimelineEntry } from "../components/TimelineEntry";
import { MaterialsSection } from "../components/MaterialsSection";
import { NowPrintingHero } from "../components/NowPrintingHero";

type TabId = EntryCategory | "all" | "materials" | "about";

const TABS: { id: TabId; label: string }[] = [
  { id: "all", label: "Tudo" },
  { id: "print", label: "🖨️ Impressão" },
  { id: "issue", label: "⚠️ Problemas" },
  { id: "maintenance", label: "🔨 Manutenção" },
  { id: "materials", label: "🧵 Materiais" },
  { id: "about", label: "👋 Sobre" },
];

export function Home() {
  const [prints, setPrints] = useState<Print[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabId>("print");

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;

    async function load() {
      clearTimeout(timer);
      // Fast while something is printing, slow when idle, nothing at all in a background tab.
      let next = 60000;
      try {
        const items = await fetchPrints();
        if (items.some((p) => p.status === "printing" || p.status === "paused")) next = 5000;
        if (!cancelled) {
          setPrints(items);
          setError(null);
        }
      } catch {
        if (!cancelled) setError("Não deu pra carregar o histórico agora.");
      }
      clearTimeout(timer); // two loads can overlap when the tab comes back mid-request
      if (!cancelled && !document.hidden) timer = setTimeout(load, next);
    }

    const onVisible = () => {
      if (document.hidden) clearTimeout(timer);
      else load();
    };
    load();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  useEffect(() => {
    const active = prints?.some((p) => p.status === "printing");
    document.title = active ? "🖨️ imprimindo… · 3D Vitor Soller" : "3D · Vitor Soller";
  }, [prints]);

  const activePrints = useMemo(() => prints?.filter((p) => p.status === "printing") ?? [], [prints]);

  const filtered = useMemo(() => {
    if (!prints) return null;
    // Whatever's printing right now lives in the hero above, not the
    // timeline — it "graduates" into history once it's actually done.
    const rest = prints.filter((p) => p.status !== "printing");
    if (tab === "all" || tab === "materials" || tab === "about") return rest;
    return rest.filter((p) => (p.category ?? "print") === tab);
  }, [prints, tab]);

  return (
    <div>
      {activePrints.map((p) => (
        <NowPrintingHero key={p.id} print={p} />
      ))}

      {prints && <StatsStrip prints={prints} />}

      <div className="tabs">
        {TABS.map((t) => (
          <button key={t.id} className={`tab ${tab === t.id ? "active" : ""}`} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>

      {tab === "materials" && <MaterialsSection />}
      {tab === "about" && <AboutStrip />}
      {tab !== "materials" && tab !== "about" && (
        <>
          {error && <div className="empty-state">{error}</div>}
          {!error && filtered === null && <div className="empty-state">carregando…</div>}
          {!error && filtered !== null && filtered.length === 0 && (
            <div className="empty-state">nada por aqui ainda.</div>
          )}
          {!error && filtered && filtered.length > 0 && (
            <>
              <div className="timeline">
                {filtered.map((p, i) => (
                  <TimelineEntry key={p.id} print={p} index={i} />
                ))}
              </div>
              <div className="timeline-end">
                <p>🎉 Parabéns, você chegou no final do histórico!</p>
                <button onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}>voltar pro início ↑</button>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
