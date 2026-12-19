import { expect, test } from "vitest";
import { BatchItem, rankBatch, status } from "./batchReview";
import { scoreDelta, toggleTweak } from "./Evaluation";
import type { Change } from "./Refine";

function item(
  name: string,
  latest: number | null,
  overrides: Partial<BatchItem> = {},
): BatchItem {
  return {
    name,
    archetype: "",
    pitch: "",
    chips: [],
    lint: 0,
    error: null,
    kept: false,
    status: "completed",
    exists: true,
    deleted: false,
    scores: null,
    initial_overall: 83,
    initial_run_id: "original",
    latest_overall: latest,
    latest_run_id: "current",
    grade_count: 2,
    ...overrides,
  };
}

test("deltas retain score precision for gains, ties and regressions", () => {
  expect(scoreDelta(87.6, 83)).toBe(4.6);
  expect(scoreDelta(80, 81.2)).toBe(-1.2);
  expect(scoreDelta(87.48, 87.48)).toBe(0);
  expect(scoreDelta(87.48, 87.49)).toBe(-0.01);
});

test("tweak alternatives for one field can each be selected on their own", () => {
  const bio = { path: "data.description", before: "Old", after: "New" };
  const first = {
    path: "data.extensions.escalation_profile.takeover_style",
    before: "Direct",
    after: "Patient",
  };
  const second = { ...first, after: "Reserved" };
  const selected = [bio, first, second].reduce<Change[]>(toggleTweak, []);
  expect(selected).toEqual([bio, second]);
  expect(toggleTweak(selected, first)).toEqual([bio, first]);
  expect(toggleTweak(selected, second)).toEqual([bio]);
});

test("rank live scores, preserving zero and leaving ungraded and unavailable rows last", () => {
  const high = item("C", 91, { initial_overall: 70 });
  const low = item("A", 0, { initial_overall: 90 });
  const ungraded = item("B", null);
  const failed = item("E", null, { status: "failed", exists: false });
  const deleted = item("D", null, { deleted: true, exists: false });
  const rows = [deleted, ungraded, failed, low, high];
  expect(rankBatch(rows, "highest", "")).toEqual([
    high,
    low,
    ungraded,
    failed,
    deleted,
  ]);
  expect(rankBatch(rows, "lowest", "")).toEqual([
    low,
    high,
    ungraded,
    failed,
    deleted,
  ]);
  expect(rankBatch(rows, "name", "")).toEqual([
    low,
    ungraded,
    high,
    failed,
    deleted,
  ]);
  expect(rows[0]).toBe(deleted);
});

test("review decisions filter independently of grades", () => {
  const kept = item("A", null, { kept: true });
  const failedGrade = item("B", null, { status: "failed" });
  const deleted = item("C", null, { deleted: true, exists: false });
  const rows = [kept, failedGrade, deleted, item("D", 85)];
  expect(rankBatch(rows, "highest", "Kept")).toEqual([kept]);
  expect(rankBatch(rows, "highest", "Deleted")).toEqual([deleted]);
  expect(rankBatch(rows, "highest", "Failed")).toEqual([failedGrade]);
  expect(status({ ...failedGrade, latest_overall: 84 })).toBe("Ready");
  expect(status(rows[3])).toBe("Ready");
});
