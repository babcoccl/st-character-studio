import { expect, test } from "vitest";
import { rescale } from "./Editor";
import { resolve } from "./ui";
test("scales all milestones in place", () => {
  const milestones = Array.from({ length: 7 }, () => ({ at: 0 }));
  rescale(milestones, 200);
  expect(milestones.map((m) => m.at)).toEqual([0, 60, 130, 200, 250, 310, 380]);
});
test("resolves picks independently and leaves other macros intact", () => {
  expect(resolve("{{user}} {{pick::red::blue}} {{pick::1::2}}")).toMatch(
    /^\{\{user\}\} (red|blue) [12]$/,
  );
});
