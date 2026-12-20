export type BatchItem = {
  status: "completed" | "failed";
  name: string;
  archetype: string;
  pitch: string;
  chips: string[];
  lint: number;
  error: string | null;
  kept: boolean;
  exists: boolean;
  deleted: boolean;
  scores: Record<string, number> | null;
  initial_overall: number | null;
  initial_run_id: string | null;
  latest_overall: number | null;
  latest_run_id: string | null;
  grade_count: number;
  face_count?: number;
  outfit_preview_count?: number;
  requested_looks?: number;
  wardrobe_collection?: { id: number; name: string; category: string };
};

export function status(item: BatchItem) {
  if (item.deleted) return "Deleted";
  if (item.kept) return "Kept";
  return item.status === "failed" && item.latest_overall == null
    ? "Failed"
    : "Ready";
}

export function rankBatch(items: BatchItem[], sort: string, filter: string) {
  return items
    .filter((item) => !filter || status(item) === filter)
    .sort((a, b) => {
      if (a.deleted !== b.deleted) return a.deleted ? 1 : -1;
      if (a.exists !== b.exists) return a.exists ? -1 : 1;
      if (sort === "name") return a.name.localeCompare(b.name);
      if (a.latest_overall == null) return b.latest_overall == null ? 0 : 1;
      if (b.latest_overall == null) return -1;
      const diff = b.latest_overall - a.latest_overall;
      return sort === "lowest" ? -diff : diff;
    });
}
