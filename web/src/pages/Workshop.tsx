import { useEffect } from "react";
import { Link } from "react-router-dom";
import { usePrints } from "../api/usePrints";
import { StatusBadge } from "../components/StatusBadge";
import printerPhoto from "../assets/printer-setup.webp";
import { formatDate } from "../utils/format";

export function Workshop() {
  const { prints } = usePrints();
  useEffect(() => {
    document.title = "Impressora, 3D Vitor Soller";
  }, []);
  const done = prints?.filter((p) => p.status === "completed" && (p.category ?? "print") === "print") ?? [];
  const hours = Math.round(done.reduce((sum, p) => sum + (p.durationSeconds ?? 0), 0) / 3600);
  const kilos = (prints ?? []).reduce((sum, p) => sum + (p.filamentGrams ?? 0), 0) / 1000;
  const log = prints?.filter((p) => p.category === "issue" || p.category === "maintenance") ?? [];

  return (
    <>
      <div className="printer">
        <img src={printerPhoto} alt="Ender 3 V3 do Vitor, com sonda 3D Touch e webcam" />
        <div>
          <h1>Ender 3 V3</h1>
          <p>
            Controlada de longe pelo OctoPrint num Raspberry Pi, com sonda 3D Touch para nivelar a mesa e webcam para
            acompanhar. As peças são modeladas em CadQuery e OpenSCAD e fatiadas no CuraEngine. O histórico entra aqui
            sozinho conforme elas saem da impressora.
          </p>
          {prints && (
            <dl>
              <div><dt>Peças</dt><dd>{done.length}</dd></div>
              <div><dt>Imprimindo</dt><dd>{hours} h</dd></div>
              <div><dt>Filamento</dt><dd>{kilos.toLocaleString("pt-BR", { maximumFractionDigits: 2 })} kg</dd></div>
            </dl>
          )}
        </div>
      </div>
      {log.length > 0 && <h2 className="title">Problemas e manutenção</h2>}
      {log.map((p) => (
        <Link key={p.id} to={`/impressoes/${p.id}`} className="log">
          <time>{formatDate(p.finishedAt ?? p.startedAt ?? p.createdAt)}</time>
          <div>
            <h3>{p.title}</h3>
            <p>{p.description}</p>
          </div>
          <StatusBadge status={p.status} />
        </Link>
      ))}
    </>
  );
}
