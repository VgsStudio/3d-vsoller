import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import type { Print } from "../types";
import { filamentsFromHistory, type Filament } from "../data/filaments";
import { fetchFilaments, fetchPrints } from "./client";

interface Data {
  prints: Print[] | null;
  filaments: Filament[];
  error: boolean;
}

const Ctx = createContext<Data>({ prints: null, filaments: [], error: false });
export const usePrints = () => useContext(Ctx);

export function PrintsProvider({ children }: { children: ReactNode }) {
  const [prints, setPrints] = useState<Print[] | null>(null);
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
        const [items, filaments] = await Promise.all([fetchPrints(), fetchFilaments()]);
        if (items.some((p) => p.status === "printing" || p.status === "paused")) next = 5000;
        if (!cancelled) {
          setPrints(items);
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

  const filaments = stock ?? (prints ? filamentsFromHistory(prints) : []);
  return <Ctx.Provider value={{ prints, filaments, error }}>{children}</Ctx.Provider>;
}
