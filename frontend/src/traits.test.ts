import { describe, expect, it } from "vitest";
import {
  addValues,
  allowed,
  conflicts,
  empty,
  mode,
  reset,
  summary,
} from "./traits";

const rules = {
  include: { hair_color: ["Auburn", "Copper red"], age_bracket: ["22–25"] },
  exclude: { genre_setting: ["frontier", "FANTASY"] },
  global_exclude: ["Glasses"],
  custom_twist: "A second chance",
};

describe("trait constraints", () => {
  it("trims and deduplicates custom picks without mutating the original", () => {
    const values = ["Copper red"];
    expect(addValues(values, " copper RED, Auburn, ,AUBURN")).toEqual([
      "Copper red",
      "Auburn",
    ]);
    expect(values).toEqual(["Copper red"]);
  });

  it("labels single and batch choices and section resets", () => {
    expect(mode(0, true)).toBe("Random");
    expect(mode(1, false)).toBe("Fixed");
    expect(mode(2, true)).toBe("Cycles 2");
    expect(mode(2, false)).toBe("Picks 1 of 2");
    const keys = ["hair_color", "genre_setting", "age_bracket"];
    expect(summary(rules, keys, true)).toBe("1 fixed · 1 cycling · 2 excluded");
    expect(reset(rules, ["hair_color", "genre_setting"])).toEqual({
      ...rules,
      include: { age_bracket: ["22–25"] },
      exclude: {},
    });
    expect(summary(empty, keys, false)).toBe("All random");
    expect(summary(empty, keys, false, { age_bracket: true })).toBe("1 fixed");
    expect(
      summary({ ...rules, global_exclude: ["Copper"] }, ["hair_color"], true),
    ).toBe("1 fixed");
  });

  it("flags exact conflicts, exhausted pools and stale rolls", () => {
    const pools = {
      genre_setting: ["Sci-fi frontier", "Dark fantasy court"],
      distinguishing_features: [],
    };
    expect(conflicts(rules, pools)).toEqual({
      genre_setting: expect.stringContaining("No choices"),
    });
    expect(
      conflicts({ ...rules, global_exclude: ["auburn"] }, {}).hair_color,
    ).toContain("Auburn");
    expect(
      conflicts({ ...rules, exclude: { hair_color: ["AUBURN"] } }, {})
        .hair_color,
    ).toContain("Auburn");
    expect(
      conflicts(
        { ...rules, include: { genre_setting: ["Mountain cabin"] } },
        pools,
      ),
    ).toEqual({});
    expect(allowed(rules, "distinguishing_features", "Round glasses")).toBe(
      false,
    );
    expect(allowed(rules, "hair_color", "Black")).toBe(false);
    expect(allowed(rules, "hair_color", "Auburn")).toBe(true);
  });
});
