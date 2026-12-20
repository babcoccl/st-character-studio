import { test, expect } from "vitest";
import fixture from "../../packages/bond-engine/fixtures.json";
import {
  createCampaignTimeline,
  stepCampaignTurn,
  advanceChapter,
  compileCampaignPrompt,
} from "../../packages/campaign-engine/campaign_engine.js";

const chapter = {
  id: "first",
  number: 1,
  title: "Embark",
  location: "Harbor",
  active_roles: ["a", "b"],
  objective: "Find the log",
  beats: ["Board", "Meet the captain"],
  heat_policy: "slow_burn",
};
const pair = {
  id: "ab",
  role_a: "a",
  role_b: "b",
  label: "Rivals",
  tension: "Both want the wheel.",
};
const manifest = {
  id: "voyage",
  roles: ["a", "b", "c"].map((id, i) => ({
    id,
    character_name: ["Elena", "Julian", "Amara"][i],
    relationship_profile: fixture.profile,
  })),
  chapters: [
    chapter,
    { ...chapter, id: "second", number: 2, active_roles: ["a", "c"] },
  ],
  pair_dynamics: [pair, { ...pair, id: "ac", role_b: "c", label: "Partners" }],
};
const start = createCampaignTimeline(manifest, () => 0);
function turn(timeline, i) {
  const value = { ...fixture.base, ...fixture.turns[i] };
  return stepCampaignTurn(timeline, manifest, {
    active_role_ids: ["a", "a", "c"],
    per_role_classification: { a: value, b: value, c: value },
  });
}

test("only involved on-stage roles step, with independent memories, discoveries and action beats", () => {
  const first = turn(start, 0);
  expect(Object.keys(first.per_role_results)).toEqual(["a"]);
  expect(first.per_role_results.a.newly_discovered).toEqual(["wit"]);
  expect(first.timeline.cast_states.a.campaign.memories).toHaveLength(1);
  const second = turn(first.timeline, 1);
  expect(second.per_role_results.a.newly_unlocked_actions).toEqual(
    fixture.profile.special_actions,
  );
  expect(second.per_role_results.a.satiated_tags).toBeDefined();
  expect(second.timeline.cast_states.a.campaign.bond.trust).toBeGreaterThan(0);
  expect(second.timeline.cast_states.b).toEqual(start.cast_states.b);
  expect(second.timeline.cast_states.c).toEqual(start.cast_states.c);
  expect(start).toEqual(createCampaignTimeline(manifest, () => 0));
  const prompt = compileCampaignPrompt(second.timeline, manifest);
  expect(prompt).toContain("Share the map");
  expect(prompt).toContain("Between Elena and Julian");
  expect(prompt).not.toMatch(/Amara|Partners/);
});

test("exit stays latched until explicit advance and refreshes scenes only", () => {
  expect(() => advanceChapter(start, manifest, "")).toThrow();
  const ready = stepCampaignTurn(turn(start, 0).timeline, manifest, {
    completed_beat_indices: [0, 0, 99, -1],
    exit_condition_met: true,
    exit_reason: "Aboard",
  });
  expect(ready.newly_completed_beats).toEqual(["Board"]);
  expect(ready.newly_exit_ready).toBe(true);
  const waiting = stepCampaignTurn(ready.timeline, manifest, {
    completed_beat_indices: [0],
  });
  expect(waiting.newly_completed_beats).toEqual([]);
  expect(waiting.newly_exit_ready).toBe(false);
  expect(waiting.timeline).toMatchObject({
    active_chapter_index: 0,
    exit_ready: true,
    exit_reason: "Aboard",
  });
  expect(compileCampaignPrompt(waiting.timeline, manifest)).not.toContain(
    "Board",
  );
  const next = advanceChapter(
    waiting.timeline,
    manifest,
    "We sailed",
    () => 0.9,
  );
  expect(next).toMatchObject({
    active_chapter_index: 1,
    total_turn: 3,
    chapter_turn: 0,
    exit_ready: false,
    exit_reason: "",
    recaps: [
      {
        chapter_id: "first",
        number: 1,
        title: "Embark",
        summary: "We sailed",
        ts: 3,
      },
    ],
  });
  expect(next.cast_states.a.campaign).toEqual(
    waiting.timeline.cast_states.a.campaign,
  );
  for (const id of ["a", "c"])
    expect(next.cast_states[id].scene).toMatchObject({
      turn: 0,
      satiation: [],
      tonights_need: "adventure",
    });
  expect(compileCampaignPrompt(next, manifest)).toContain(
    "Previously: We sailed",
  );
  expect(() =>
    advanceChapter({ ...next, exit_ready: true }, manifest, ""),
  ).toThrow();
});

test("pair shifts keep the latest four notes without changing the blueprint", () => {
  let timeline = start;
  for (const note of ["old", "a", "b", "c", "d"])
    timeline = stepCampaignTurn(timeline, manifest, {
      pair_shift: { pair_id: "ab", new_label: "Allies", note },
    }).timeline;
  expect(timeline.pair_dynamics[0]).toMatchObject({
    status: "Allies",
    notes: ["a", "b", "c", "d"],
  });
  expect(start.pair_dynamics[0].notes).toEqual([]);
  expect(pair.label).toBe("Rivals");
  expect(compileCampaignPrompt(timeline, manifest)).toContain("(Allies)");
});

test("all authored and runtime text obeys the zero-leak invariant", () => {
  const contaminated = {
    ...manifest,
    chapters: [
      {
        ...chapter,
        title: "Trust １２",
        location: "Cool +5",
        beats: ["Affection -22 points", "Look around"],
        objective: "Irritation: 5.2, Respect, Comfort, Familiarity",
        heat_policy: "Heat_Tier_Warm",
      },
    ],
  };
  const timeline = stepCampaignTurn(turn(start, 8).timeline, manifest, {
    pair_shift: {
      pair_id: "ab",
      new_label: "Blaze",
      note: "Assertiveness Playfulness Tempo Resentment Amusement Engagement",
    },
  }).timeline;
  timeline.recaps = ["stale", "Simmer", "Ignite", "Scorch INFERNO"].map(
    (summary) => ({ summary }),
  );
  const prompt = compileCampaignPrompt(timeline, contaminated);
  expect(prompt).toContain("Look around");
  expect(prompt).not.toMatch(
    /stale|\p{N}|affection|trust|respect|comfort|familiarity|irritation|resentment|amusement|engagement|heat|assertiveness|playfulness|tempo|cool|warm|simmer|ignite|blaze|scorch|inferno|tier|score|points?/iu,
  );
});
