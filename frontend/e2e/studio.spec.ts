import { test, expect } from "@playwright/test";
test("edit, prune, grade and draft in the isolated studio", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.goto("/");
  await expect(
    page.getByText("Elena Moreau", { exact: true }).first(),
  ).toBeVisible();
  for (const tab of [
    "Pacing",
    "Wardrobe",
    "Repertoire",
    "Story arc",
    "RP prose",
    "Lorebook",
    "Visual & LoRA",
  ])
    await button(tab).click();
  const strength = page.getByText("0.65", { exact: true });
  await expect(strength).toBeVisible();
  expect(
    await strength.evaluate(
      (element) =>
        element.clientHeight <= Math.ceil(parseFloat(getComputedStyle(element).lineHeight)),
    ),
  ).toBe(true);
  await page.getByLabel("Short reference").fill("Art conservator");
  await button("Save & sync PNG").click();
  await expect(page.getByRole("status")).toContainText("synced");
  await button("Datasets").click();
  await button("000.png").click();
  await page.keyboard.press("ArrowRight");
  await expect(page.locator(".viewer img")).toHaveAttribute("src", /001.png/);
  await page.keyboard.press("d");
  await expect(page.locator(".viewer img")).toHaveAttribute("src", /002.png/);
  await page.keyboard.press("z");
  await expect(page.locator(".viewer img")).toHaveAttribute("src", /001.png/);
  await page.getByLabel("Caption").fill("Edited caption");
  await button("Save caption").click();
  await expect(page.getByRole("status")).toContainText("Caption saved");
  await page.keyboard.press("Escape");
  await button("Merge to v2 & write YAML").click();
  await expect(page.getByText("Copy commands")).toBeVisible();
  await button("Grader").click();
  await page.getByLabel("Julian").check();
  await page.getByLabel("Amara").check();
  await button("Batch grade").click();
  await expect(page.locator("tbody tr")).toHaveCount(3);
  await expect(page.getByText("Elena · Transcript")).toBeVisible();
  await button("Settings").click();
  await button("Save & test connections").click();
  await expect(page.getByRole("status")).toContainText("Settings saved");
  await button("Drafter").click();
  await page
    .getByPlaceholder(/Age range/)
    .fill("A cartographer in her thirties");
  for (const action of [
    "Pitch three concepts",
    "Profiles",
    "Prose & openings",
    "World & repertoire",
    "Lint card",
    "Save card & PNG",
    "Send to playtest grader",
  ])
    await button(action).click();
  await expect(page.getByLabel("Mira Vale")).toBeChecked();
  expect(errors).toEqual([]);
});
