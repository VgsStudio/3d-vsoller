import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { Print } from "../types";
import { filamentsFromHistory, type Filament } from "../data/filaments";
import { fetchFilaments, fetchPrints } from "./client";

interface Data {
  prints: Print[] | null;
  /** Pieces that fit together. Each print is in one set at most. */
  sets: Print[];
  filaments: Filament[];
  error: boolean;
}

const Ctx = createContext<Data>({ prints: null, sets: [], filaments: [], error: false });
export const usePrints = () => useContext(Ctx);

export function PrintsProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Print[] | null>(null);
  const [stock, setStock] = useState<Filament[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;

    async function load() {
      clearTimeout(timer);
      // Fast while something is printing, slow when idle, nothing at all in a background tab.
      let next = 60000;
      try {
        const [found, filaments] = await Promise.all([fetchPrints(), fetchFilaments()]);
        if (found.some((p) => p.status === "printing" || p.status === "paused")) next = 5000;
        if (!cancelled) {
          setItems(found);
          setStock(filaments);
          setError(false);
        }
      } catch {
        if (!cancelled) setError(true);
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

  const [prints, sets] = useMemo(() => {
    if (!items) return [null, []];
    const pieces = items.filter((p) => p.category !== "set");
    const ids = new Set(pieces.map((p) => p.id));
    // "cancelled" is a set that Vitor took apart; a set with a piece that left the site is incomplete
    const whole = (s: Print) => s.category === "set" && s.status === "completed" && !!s.parts?.length && s.parts.every((part) => ids.has(part.printId));
    return [pieces, items.filter(whole)];
  }, [items]);
  const filaments = stock ?? (prints ? filamentsFromHistory(prints) : []);
  return <Ctx.Provider value={{ prints, sets, filaments, error }}>{children}</Ctx.Provider>;
}
