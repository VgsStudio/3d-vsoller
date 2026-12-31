export type PrintStatus =
  | "queued"
  | "printing"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled"
  | "open"
  | "monitoring"
  | "resolved";

export type EntryCategory = "print" | "issue" | "maintenance" | "set";

/** One piece of a set, already in its place. `out` is the way it comes out, zero for the one that stays. */
export interface SetPart {
  key: string;
  printId: string;
  out: [number, number, number];
}

export interface PrintSettings {
  layerHeight?: number;
  layers?: number;
  nozzle?: number;
  bed?: number;
  infill?: number;
  walls?: number;
  supports?: boolean;
}

export interface Print {
  id: string;
  title: string;
  description?: string;
  category?: EntryCategory;
  status: PrintStatus;
  progressPercent?: number;
  material?: string;
  filamentId?: string | null;
  dimensions?: string;
  filamentGrams?: number;
  printer?: string;
  nozzleTemp?: number;
  nozzleTarget?: number;
  bedTemp?: number;
  bedTarget?: number;
  startedAt?: string | null;
  finishedAt?: string | null;
  durationSeconds?: number | null;
  hidden?: boolean;
  stlKey?: string | null;
  gcodeKey?: string | null;
  photos?: string[];
  bedPhotoKey?: string | null;
  renderKey?: string | null;
  previewKey?: string | null;
  thumbKey?: string | null;
  settings?: PrintSettings;
  tags?: string[];
  /** Only on category "set": pieces that fit together, found by nuvem/conjuntos.py. */
  parts?: SetPart[];
  createdAt: number;
  updatedAt: number;
}
