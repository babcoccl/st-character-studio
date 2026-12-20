import { expect, it } from "vitest";
import { nextLooks } from "./Casting";
import { outfitText, toggle } from "./WardrobeCatalog";

it("renders one-piece labels without placeholder bottoms", () => {
  for (const bottom of ["N/A (one-piece dress)", "na", " None "]) {
    expect(outfitText({ top: "Blue dress", bottom, footwear: "Loafers" })).toBe(
      "Blue dress · Loafers",
    );
  }
  expect(outfitText({ top: "Jacket", bottom: "Navy slacks" })).toBe(
    "Jacket · Navy slacks",
  );
});

it("keeps collection and item choices unique, including the first item", () => {
  expect(toggle([0, 2], 0)).toEqual([2]);
  expect(toggle([2], 0)).toEqual([2, 0]);
});

it("fills missing or stale looks without replacing ready shots", () => {
  const shots = [
    { outfit_index: 0, stale: false },
    { outfit_index: 2, stale: true },
  ];
  expect(nextLooks(5, shots, 2)).toEqual([1, 2]);
  expect(nextLooks(1, shots, 3)).toEqual([]);
});
