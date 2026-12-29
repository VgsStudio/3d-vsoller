import type { PrintStatus } from "../types";

const LABELS: Record<PrintStatus, string> = {
  queued: "Na fila",
  printing: "Imprimindo",
  paused: "Pausado",
  completed: "Concluído",
  failed: "Falhou",
  cancelled: "Cancelado",
  open: "Em aberto",
  monitoring: "Acompanhando",
  resolved: "Resolvido",
};

const BAD = ["failed", "cancelled", "open"];

export function StatusBadge({ status }: { status: PrintStatus }) {
  return <span className={BAD.includes(status) ? "badge bad" : "badge"}>{LABELS[status] ?? status}</span>;
}
