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
        element.clientHeight <=
        Math.ceil(parseFloat(getComputedStyle(element).lineHeight)),
    ),
  ).toBe(true);
  await page.getByLabel("Short reference").fill("Art conservator");
  await button("Local Gemma-4 Refine").click();
  await expect(page.getByLabel("Pass 4 provider")).toHaveValue("local_gemma4");
  await page.getByLabel("Local direction note").fill("Keep the voice direct");
  await button("Propose changes").click();
  await button("Deselect all").click();
  await page.getByLabel("First message", { exact: true }).check();
  const original = await (
    await page.request.get("/api/characters/Elena")
  ).json();
  await button("Apply selected changes").click();
  await expect(page.getByText("Unsaved changes")).toBeVisible();
  expect(
    await (await page.request.get("/api/characters/Elena")).json(),
  ).toEqual(original);
  await button("Save & sync PNG").click();
  await expect(page.getByRole("status")).toContainText("synced");
  const saved = await (await page.request.get("/api/characters/Elena")).json();
  expect(saved.data.first_mes).toContain("Look closer");
  expect(saved.data.description).toEqual(original.data.description);
  expect(saved.data.extensions.visual_profile.short_ref).toEqual(
    "Art conservator",
  );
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
  await button("Expand Elena history").click();
  const preview = page.getByRole("dialog", { name: "Diff & Restore" });
  const reason = "This run belongs to a deleted character with the same name";
  await page.route(
    "**/grader/runs/*/card-diff",
    (route) => route.fulfill({ status: 409, json: { detail: reason } }),
    { times: 1 },
  );
  await button("Diff & Restore").click();
  await expect(preview.getByRole("alert")).toHaveText(reason);
  await expect(preview).not.toContainText("Loading");
  await expect(button("Restore card to this run")).toBeDisabled();
  await button("Cancel").click();
  await button("Diff & Restore").click();
  await expect(preview).toContainText("Card fields are identical.");
  await button("Cancel").click();
  await button("Batch grade").click();
  const history = page.locator(".leaderboard .history-row");
  await expect(history.locator(".run-meta b")).toHaveText(["Run #2", "Run #1"]);
  await history.last().getByRole("button", { name: "Inspect" }).click();
  await expect(page.locator(".evaluation")).toContainText("A · Elena #1");
  const search = page.getByLabel("Filter by character");
  await search.fill("Amara");
  await button("Expand all").click();
  await search.clear();
  await expect(history).toHaveCount(4);
  await search.fill("Elena");
  await button("Collapse all").click();
  await search.clear();
  await expect(button("Collapse Amara history")).toBeVisible();
  await button("Expand Elena history").click();
  await history
    .filter({ has: page.getByLabel("Select Amara run 1") })
    .getByRole("button", { name: "Compare" })
    .click();
  await expect(page.locator(".evaluation")).toContainText("B · Amara #1");
  await expect(
    page.locator(".evaluation .bar b").filter({ hasText: /\d+\.\d{3}/ }),
  ).toHaveCount(0);
  await expect(page.locator(".transcript-pair")).toContainText(
    "Amara · Transcript B · #1",
  );
  await page.getByLabel("Select Elena run 1").check();
  await button("Collapse Elena history").click();
  await button("All Runs").click();
  await expect(page.getByLabel("Select Elena run 1")).toBeChecked();
  await page.getByLabel("Select Julian run 1").check();
  await button("By Character").click();
  await button("Clean up runs (2)").click();
  await button("Delete 2 runs").click();
  await button("Expand all").click();
  await expect(history).toHaveCount(4);
  await expect(page.locator(".evaluation")).toHaveCount(0);
  await expect(page.getByLabel("Select Amara run 2")).toBeVisible();
  await button("Settings").click();
  await button("Edit Devin CLI (Astra 6.3)").click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel("Argument 7", { exact: true })).toHaveValue(
    "--prompt-file",
  );
  await expect(dialog.getByLabel("Argument 8", { exact: true })).toHaveValue(
    "{prompt_file}",
  );
  await expect(dialog.getByLabel("Input mode")).toHaveValue("prompt_file");
  expect(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
    true,
  );
  await dialog.getByLabel("Timeout (seconds)").fill("160");
  await button("Save provider").click();
  await expect(dialog).toBeHidden();
  await button("Test provider").last().click();
  await expect(page.getByText(/Simulated ·/)).toBeVisible();
  await button("Edit pools").click();
  await dialog
    .getByLabel("Pool", { exact: true })
    .selectOption("core_motivation");
  await dialog.getByLabel("Core motivation 1").fill("A lost heirloom");
  await button("Save pools").click();
  await expect(dialog).toBeHidden();
  await button("Save & test connections").click();
  await expect(page.getByRole("status")).toContainText("Settings saved");
  await button("Drafter").click();
  await expect(page.getByLabel("Pass 1 provider")).toHaveValue(
    "devin_cli_astra",
  );
  expect(
    await page
      .locator(".routing")
      .evaluate((el) => el.scrollWidth <= el.clientWidth),
  ).toBe(true);
  await button("Lock Age bracket").click();
  const age = page.getByLabel("Age bracket", { exact: true });
  const genre = page.getByLabel("Genre / setting", { exact: true });
  const locked = await age.inputValue();
  const setting = await genre.inputValue();
  await button("Roll all unlocked").click();
  await expect(genre).not.toHaveValue(setting);
  await expect(age).toHaveValue(locked);
  const newSetting = await genre.inputValue();
  const palette = page.getByLabel("Visual palette", { exact: true });
  const oldPalette = await palette.inputValue();
  await button("Re-roll Visual palette").click();
  await expect(palette).not.toHaveValue(oldPalette);
  await expect(genre).toHaveValue(newSetting);
  await page
    .getByLabel("Optional twist / guardrail")
    .fill("A cartographer in her thirties");
  await page.getByLabel("Pass 1 provider").selectOption("local_gemma4");
  await button("Pitch three concepts").click();
  await expect(page.getByLabel("Pass 2 provider")).toHaveValue(
    "devin_cli_astra",
  );
  await expect(page.locator(".execution")).toContainText("Local Gemma");
  await button("Profiles").click();
  await button("Prose & openings").click();
  await expect(page.getByLabel("Pass 4 provider")).toBeVisible();
  const draft = page.getByLabel("Editable draft");
  const validDraft = await draft.inputValue();
  await draft.fill("{}");
  await button("Deep refinement").click();
  await expect(page.getByRole("status")).toContainText("data.name");
  await expect(draft).toHaveValue("{}");
  await draft.fill(validDraft);
  for (const action of [
    "Deep refinement",
    "Propose changes",
    "Re-run refinement",
    "Apply selected changes",
    "Lint card",
    "Save card & PNG",
    "Send to playtest grader",
  ])
    await button(action).click();
  await expect(page.getByLabel("Mira Vale")).toBeChecked();
  expect(errors).toEqual([]);
});

test("switching to Batch factory guards an unpitched single-card twist", async ({
  page,
}) => {
  await page.goto("/");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await button("Drafter").click();
  const twist = page.getByRole("textbox", {
    name: "Optional twist / guardrail",
    exact: true,
  });
  await twist.fill("A late arrival");
  page.once("dialog", (dialog) => dialog.dismiss());
  await button("Batch factory").click();
  await expect(twist).toHaveValue("A late arrival");
  page.once("dialog", (dialog) => dialog.accept());
  await button("Batch factory").click();
  await expect(button("Configure & run")).toBeVisible();
  await button("Single card").click();
  await expect(twist).toHaveValue("");
});

test("batch sorting stays in view alongside the selected inspector", async ({
  page,
}) => {
  await page.goto("/");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await button("Drafter").click();
  await button("Batch factory").click();
  await page.getByLabel(/Characters to generate/).fill("2");
  await button("Batch generate 2 characters").click();
  const cohort = page.getByRole("region", { name: "Batch cohort" });
  const sort = cohort.getByLabel("Sort cohort");
  await expect(cohort.getByRole("button", { name: /^Inspect / })).toHaveCount(
    2,
    { timeout: 15000 },
  );
  for (const [width, height] of [
    [1280, 800],
    [1440, 900],
  ]) {
    await page.setViewportSize({ width, height });
    await expect(sort).toBeInViewport({ ratio: 1 });
    expect(
      await cohort.evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBe(true);
    await expect(button("Tweak from evaluation")).toBeInViewport({ ratio: 1 });
    await expect(button("Re-grade")).toBeInViewport({ ratio: 1 });
  }
  const selected = cohort.locator('.select-card[aria-pressed="true"]');
  const original = await selected.getAttribute("aria-label");
  await sort.selectOption("name");
  await expect(selected).toHaveAttribute("aria-label", original!);
});
