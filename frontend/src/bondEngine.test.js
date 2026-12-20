import { expect, test } from "vitest";
import { readFileSync } from "node:fs";
import {
  INTERACTION_TAGS,
  createInitialCampaignState,
  createInitialSceneState,
  stepTurn,
  deriveRelationshipSummary,
  compileBehaviorPrompt,
  fireSpecialAction,
} from "../../packages/bond-engine/bond_engine.js";
import { replay } from "../../packages/bond-engine/replay.mjs";
import fixture from "../../packages/bond-engine/fixtures.json";
import balance from "../../packages/bond-engine/balance.json";

const { profile, base } = fixture;
function initial(p = {}) {
  const campaign = createInitialCampaignState(p);
  return { campaign, scene: createInitialSceneState(p, campaign, () => 0) };
}
const neutral = { ...base, effort: 50, personalization: 50 };
const play = (state, ...tags) => stepTurn(state, {}, { ...neutral, tags });

test("portable copy embeds exactly the shared table", () => {
  const js = readFileSync(
    new URL("../../packages/bond-engine/bond_engine.js", import.meta.url),
    "utf8",
  );
  expect(JSON.parse(js.split("const balance = ")[1].split(";")[0])).toEqual(
    balance,
  );
  expect(INTERACTION_TAGS).toEqual(Object.keys(balance.tags));
});

test("shared campaign discovers once, reveals a need, unlocks and recovers", () => {
  const run = replay(fixture);
  expect(run.map((t) => t.state.scene.heat)).toEqual([
    38.527, 70.121, 79.039, 82.383, 50.383, 57.701, 67.144, 73.022, 84.124,
    101.83, 117.564, 143.941,
  ]);
  expect(run[0].state.newly_discovered).toEqual(["wit"]);
  expect(run[0].summary.need).toBeNull();
  expect(run[1].summary.need).toBe("Needs a laugh");
  expect(run[1].state.newly_discovered).toEqual([]);
  expect(run[1].state.newly_unlocked_actions).toEqual(profile.special_actions);
  expect(run[1].prompt).toContain("Share the map");
  expect(run[4].state.newly_discovered).toEqual(["pressure", "secret"]);
  expect(run[4].summary.archetype).toBe("Love-Hate Tension");
  expect(run[5].state.campaign.bond.trust).toBe(-25.446);
  expect(run[6].state.scene.mood.irritation).toBe(0);
  expect(run[10].state.satiated_tags).toEqual([]);
  for (const { prompt } of run)
    expect(prompt).not.toMatch(/\d|points|trust|inferno/i);
});

test("input is immutable, actions fire only on demand and reset next chat", () => {
  const start = initial(profile);
  expect(deriveRelationshipSummary(start, profile).preference_chips).toEqual([
    "Honesty ✓",
    "???",
  ]);
  const next = stepTurn(start, profile, { ...base, ...fixture.turns[0] });
  expect(start).toEqual(initial(profile));
  expect(() => fireSpecialAction(next, profile, "map")).toThrow();
  const result = stepTurn(next, profile, { ...base, ...fixture.turns[1] });
  const fired = fireSpecialAction(result, profile, "map");
  expect(compileBehaviorPrompt(fired, profile)).not.toContain("Share the map");
  expect(compileBehaviorPrompt(result, profile)).toContain("Share the map");
  const scene = createInitialSceneState(profile, fired.campaign, () => 0.9);
  expect(scene.tonights_need).toBe("adventure");
  expect(scene.fired_actions).toEqual([]);
  expect(scene.heat).toBe(0);
  expect(scene.satiation).toEqual([]);
  expect(fired.campaign.familiarity).toBe(5);
});

test("later milestones cannot bypass an unmet tier", () => {
  const milestones = [0, 90, 65, 100, 125, 155, 190].map((at) => ({ at }));
  const state = initial();
  state.scene.heat = 70;
  expect(stepTurn(state, { escalation_profile: { milestones } }, neutral).scene.tier).toBe(1);
});

test("repeated tags scale down then recover after six turns", () => {
  let s = initial();
  for (const gain of [5, 3.5, 2, 0.75, 0.75]) {
    const next = play(s, "witty_banter");
    expect(next.campaign.bond.affection - s.campaign.bond.affection).toBe(gain);
    s = next;
  }
  for (let i = 0; i < 6; i++) s = play(s);
  expect(
    play(s, "witty_banter").campaign.bond.affection - s.campaign.bond.affection,
  ).toBe(5);
});

test("conflict floors compound, repair accelerates decay and bond accelerates heat", () => {
  const state = initial();
  Object.assign(state.scene.mood, {
    irritation: 100,
    resentment: 100,
    engagement: 50,
    amusement: 50,
  });
  const next = play(state, "active_listening");
  expect(next.scene.mood).toEqual({
    irritation: 65,
    resentment: 97,
    engagement: 49,
    amusement: 35,
  });
  expect(next.campaign.bond.trust).toBe(0.6);
  expect(next.scene.heat).toBe(2.86);
  expect(play(state, "sincere_apology").scene.mood.resentment).toBe(75);
  const close = initial();
  Object.assign(close.campaign.bond, { comfort: 100, trust: 100 });
  expect(play(close, "active_listening").scene.heat).toBe(15.6);
  expect(play(initial(), "active_listening").scene.heat).toBe(7.15);
});

test("memory priority, limit conditions and zero leak under untrusted prose", () => {
  const p = {
    ...profile,
    special_actions: [
      {
        id: "beat",
        requires: {},
        prompt_beat: "Affection + Trust, Warm, ８ points",
      },
    ],
  };
  const hit = { ...neutral, hit_limit_ids: ["secret"] };
  let s = stepTurn(initial(p), p, hit);
  expect(s.newly_discovered).toEqual([]);
  s.scene.public = true;
  s = stepTurn(s, p, hit);
  for (let i = 0; i < 13; i++)
    s = stepTurn(s, p, {
      ...neutral,
      memory_worthy: true,
      memory_summary: "A pleasant walk",
    });
  expect(s.campaign.memories).toHaveLength(12);
  expect(s.campaign.memories[0].impact_modifier).toBe(2);
  const prompt = compileBehaviorPrompt(s, p);
  expect(prompt.match(/Recall:/g)).toHaveLength(3);
  expect(prompt).not.toMatch(/affection|trust|warm|\d|points/i);
});

test("classification rejects unknown tags, duplicate tags and invented scores", () => {
  for (const bad of [
    { tags: ["invalid"] },
    { tags: ["teamwork", "teamwork"] },
    { points: 30 },
    { effort: 101 },
  ])
    expect(() => stepTurn(initial(), {}, { ...base, ...bad })).toThrow();
});
