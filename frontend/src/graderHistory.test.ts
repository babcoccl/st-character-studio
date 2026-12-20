import { expect, test } from "vitest";
import {
  groupRuns,
  sortRuns,
  defaultComparison,
  type Run,
} from "./graderHistory";

function run(character: string, day: number, overall: number): Run {
  return {
    id: character + day,
    character,
    overall,
    created: "2026-10-0" + day + "T12:00:00Z",
    scores: { voice: day, pacing: 8, initiative: 6, craft: 7, taste: 9 },
    has_snapshot: true,
    exists: true,
    turns_count: 8,
    persona: "Patient",
    relationship_mode: "fresh",
  };
}

const reports = [
  run("Elena", 2, 87.6),
  run("Amara", 3, 81),
  run("Elena", 1, 80),
  run("Elena", 4, 79.1),
];
const groups = groupRuns(reports);
const elena = groups.get("Elena")!;

test("groups unsorted runs newest first and computes chronological deltas", () => {
  expect(groups.size).toBe(2);
  expect(elena[0]).toMatchObject({
    number: 3,
    count: 3,
    best: 87.6,
    overall: 79.1,
    trend: -8.5,
  });
  expect(elena[1].trend).toBe(7.6);
  expect(elena[2].trend).toBeUndefined();
  expect(reports[0].id).toBe("Elena2");
});

test("compares against the preceding or best other run in the same history", () => {
  expect(defaultComparison(elena, elena[0])).toBe(elena[1]);
  expect(defaultComparison(elena, elena[1])).toBe(elena[2]);
  expect(defaultComparison(elena, elena[2])).toBe(elena[1]);
  const amara = groups.get("Amara")!;
  expect(defaultComparison(amara, amara[0])).toBeUndefined();
});

test("sorts grouped and flat rows by column and breaks ties newest first", () => {
  const rows = [...groups.values()].map((group) => group[0]);
  expect(sortRuns(rows, "character", false)[0].character).toBe("Amara");
  expect(sortRuns(rows, "overall", true)[0].character).toBe("Amara");
  for (const key of ["best", "count", "created", "voice"] as const) {
    expect(sortRuns(rows, key, true)[0].character).toBe("Elena");
    expect(sortRuns(rows, key, false)[0].character).toBe("Amara");
  }
  expect(
    sortRuns([...groups.values()].flat(), "craft", false).map((r) => r.id),
  ).toEqual(["Elena4", "Amara3", "Elena2", "Elena1"]);
});
