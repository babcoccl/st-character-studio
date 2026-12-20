import { keys, scoreDelta } from "./Evaluation";

export function runDate(created: string) {
  return new Date(created).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export type Run = {
  id: string;
  character: string;
  created: string;
  scores: Record<(typeof keys)[number], number>;
  overall: number;
  has_snapshot: boolean;
  exists: boolean;
  turns_count: number;
  persona: string;
  relationship_mode: string;
};

export type HistoryRun = Run & {
  number: number;
  count: number;
  best: number;
  trend?: number;
};

export function groupRuns(reports: Run[]) {
  const groups = new Map<string, Run[]>();
  for (const run of reports) {
    const group = groups.get(run.character) ?? [];
    group.push(run);
    groups.set(run.character, group);
  }
  const histories = new Map<string, HistoryRun[]>();
  for (const [name, group] of groups) {
    group.sort(newestFirst);
    const best = Math.max(...group.map((r) => r.overall));
    histories.set(
      name,
      group.map((run, i) => ({
        ...run,
        best,
        count: group.length,
        number: group.length - i,
        trend: group[i + 1] && scoreDelta(run.overall, group[i + 1].overall),
      })),
    );
  }
  return histories;
}

function newestFirst(a: Run, b: Run) {
  return (
    Date.parse(b.created) - Date.parse(a.created) || b.id.localeCompare(a.id)
  );
}

export type SortKey =
  | "character"
  | "created"
  | "overall"
  | "best"
  | "count"
  | (typeof keys)[number];

export function sortRuns(rows: HistoryRun[], key: SortKey, desc: boolean) {
  function value(run: HistoryRun) {
    if (key === "created") return Date.parse(run.created);
    if (key === "character") return run.character;
    if (key === "overall" || key === "best" || key === "count") return run[key];
    return run.scores[key];
  }
  return [...rows].sort((a, b) => {
    const left = value(a),
      right = value(b);
    const order =
      typeof left === "string"
        ? left.localeCompare(String(right), undefined, { sensitivity: "base" })
        : left - Number(right);
    return (desc ? -order : order) || newestFirst(a, b);
  });
}

export function defaultComparison(history: HistoryRun[], primary: HistoryRun) {
  return (
    history.find((run) => run.number === primary.number - 1) ??
    history
      .filter((run) => run.id !== primary.id)
      .sort((a, b) => b.overall - a.overall)[0]
  );
}
