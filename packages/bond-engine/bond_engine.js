// Generated from balance.json by sync_balance.py so this file can travel alone.
// prettier-ignore
const balance = {
  "tiers": [0, 30, 65, 100, 125, 155, 190],
  "decay": {"irritation": 0.65, "resentment": 0.97, "amusement": 0.7, "engagement": 0.8},
  "satiation": [1, 0.7, 0.4, 0.15],
  "window": 6,
  "needBoost": 1.35,
  "major": 15,
  "tags": {
    "friendly_greeting": {"affection": 3, "comfort": 4, "heat": 8, "engagement": 5},
    "active_listening": {"comfort": 6, "trust": 6, "heat": 13, "engagement": 9},
    "remembered_detail": {"affection": 6, "trust": 8, "heat": 16, "engagement": 12},
    "thoughtful_question": {"respect": 4, "comfort": 5, "heat": 14, "engagement": 13},
    "shared_interest": {"affection": 6, "comfort": 6, "heat": 17, "engagement": 12},
    "witty_banter": {"respect": 4, "affection": 5, "amusement": 18, "heat": 19},
    "shared_humor": {"comfort": 6, "affection": 5, "amusement": 20, "heat": 15},
    "playful_tease": {"affection": 4, "amusement": 12, "heat": 18},
    "personal_disclosure": {"trust": 9, "comfort": 5, "engagement": 12, "heat": 20},
    "offers_support": {"affection": 5, "trust": 7, "comfort": 7, "heat": 14},
    "keeps_promise": {"trust": 10, "respect": 6, "heat": 14},
    "teamwork": {"respect": 6, "trust": 6, "heat": 17, "engagement": 10},
    "spontaneous_idea": {"affection": 5, "engagement": 16, "heat": 21},
    "bold_dare": {"respect": 6, "engagement": 14, "heat": 22},
    "friendly_challenge": {"respect": 7, "amusement": 8, "heat": 16},
    "respects_boundary": {"trust": 7, "comfort": 8, "irritation": -14, "resentment": -14, "heat": 10},
    "sincere_apology": {"trust": 5, "comfort": 3, "irritation": -25, "resentment": -22, "heat": 6},
    "playful_defusal": {"amusement": 10, "irritation": -18, "resentment": -8, "heat": 9},
    "pushy_pressure": {"trust": -7, "comfort": -9, "irritation": 25, "resentment": 12, "heat": -8},
    "interruption": {"respect": -5, "irritation": 18, "engagement": -7, "heat": -4},
    "dismissive_remark": {"affection": -6, "comfort": -6, "irritation": 23, "resentment": 15, "heat": -9},
    "broken_promise": {"trust": -18, "resentment": 30, "heat": -12},
    "generic_filler": {"engagement": -4, "heat": 2}
  },
  "limits": {
    "soft": {"comfort": -4, "irritation": 20},
    "firm": {"trust": -12, "comfort": -10, "irritation": 30, "resentment": 35}
  }
};

export const INTERACTION_TAGS = Object.freeze(Object.keys(balance.tags));
const clamp = (value, min = -100, max = 100) =>
  Math.max(min, Math.min(max, value));
const round = (value) => Math.round(value * 1000) / 1000;
const axes = ["assertiveness", "playfulness", "tempo"];

export function createInitialCampaignState(profile) {
  return {
    bond: { affection: 0, trust: 0, respect: 0, comfort: 0 },
    familiarity: 0,
    discovered_preferences: (profile.preferences ?? [])
      .filter((p) => !p.hidden)
      .map((p) => p.id),
    discovered_limits: [],
    memories: [],
  };
}

export function createInitialSceneState(
  profile,
  campaignState,
  rng = Math.random,
) {
  const pool = profile.need_pool ?? [];
  const baseline = profile.escalation_profile?.baseline_buckets ?? {};
  return {
    heat: 0,
    tier: 1,
    turn: 0,
    public: false,
    mood: { irritation: 0, resentment: 0, amusement: 0, engagement: 0 },
    dynamics: {
      assertiveness: clamp(baseline.dynamic ?? 0),
      playfulness: clamp(baseline.warmth ?? 0),
      tempo: clamp(baseline.pace ?? 0),
    },
    satiation: [],
    fired_actions: [],
    need_hits: 0,
    tonights_need: pool.length
      ? pool[Math.floor(rng() * pool.length)].id
      : null,
    // Logical time keeps replays identical even when scene turns restart.
    clock: Math.max(0, ...campaignState.memories.map((m) => m.ts)),
  };
}

function checkClassification(input) {
  const inRange = (n, min, max) => Number.isInteger(n) && n >= min && n <= max;
  const strings = (values) =>
    Array.isArray(values) &&
    values.every((v) => typeof v === "string") &&
    new Set(values).size === values.length;
  if (
    Object.keys(input).length !== 8 ||
    !strings(input.tags) ||
    input.tags.some((tag) => !INTERACTION_TAGS.includes(tag)) ||
    !strings(input.hit_preference_ids) ||
    !strings(input.hit_limit_ids) ||
    !inRange(input.effort, 0, 100) ||
    !inRange(input.personalization, 0, 100) ||
    Object.keys(input.dynamic_shift ?? {}).length !== axes.length ||
    !axes.every((axis) => inRange(input.dynamic_shift[axis], -100, 100)) ||
    typeof input.memory_worthy !== "boolean" ||
    typeof input.memory_summary !== "string"
  ) {
    throw new TypeError("Invalid interaction classification");
  }
}

function available({ campaign, scene }, profile) {
  return (profile.special_actions ?? []).filter((action) => {
    const r = action.requires ?? {};
    return (
      (!action.once_per_chat || !scene.fired_actions.includes(action.id)) &&
      scene.tier >= (r.min_tier ?? 1) &&
      campaign.bond.trust >= (r.trust ?? -100) &&
      campaign.bond.comfort >= (r.comfort ?? -100) &&
      scene.dynamics.playfulness >= (r.playfulness ?? -100)
    );
  });
}

// Call only after using a beat. Merely previewing a prompt never consumes it.
export function fireSpecialAction(state, profile, id) {
  if (!available(state, profile).some((action) => action.id === id))
    throw new RangeError("Action unavailable");
  const scene = {
    ...state.scene,
    fired_actions: [...new Set([...state.scene.fired_actions, id])],
  };
  return { campaign: state.campaign, scene };
}

export function stepTurn(state, profile, classification) {
  checkClassification(classification);
  const { campaign, scene } = structuredClone(state);
  const { bond } = campaign;
  const { mood, dynamics } = scene;
  const { tags, dynamic_shift, effort, personalization } = classification;
  const {
    sensitivity = 0,
    forgiveness = 0,
    patience = 0,
    openness = 0,
  } = profile.temperament ?? {};
  const delta = { heat: 0 };
  const satiated_tags = [],
    newly_discovered = [];
  const need = profile.need_pool?.find((n) => n.id === scene.tonights_need);
  const matches = tags.filter((tag) => need?.boost_tags.includes(tag));
  scene.turn++;
  if (matches.length) scene.need_hits++;
  for (const axis of axes)
    dynamics[axis] = clamp(dynamics[axis] + dynamic_shift[axis]);
  for (const key of Object.keys(mood)) mood[key] *= balance.decay[key];

  function add(effects, factor = 1) {
    for (const [key, value] of Object.entries(effects)) {
      delta[key] = (delta[key] ?? 0) + value * factor;
    }
  }
  for (const tag of tags) {
    const count = scene.satiation.filter((turn) => turn.includes(tag)).length;
    if (count) satiated_tags.push(tag);
    const boost = matches.includes(tag) ? balance.needBoost : 1;
    add(balance.tags[tag], boost * balance.satiation[Math.min(count, 3)]);
  }
  scene.satiation = [...scene.satiation, tags.slice()].slice(-balance.window);
  function discover(id, list) {
    if (!list.includes(id)) {
      list.push(id);
      newly_discovered.push(id);
      campaign.familiarity = Math.min(100, campaign.familiarity + 5);
    }
  }
  let preference = 0;
  for (const p of profile.preferences ?? []) {
    if (!classification.hit_preference_ids.includes(p.id)) continue;
    discover(p.id, campaign.discovered_preferences);
    if (scene.tier >= (p.min_tier ?? 1))
      preference += (p.score * p.importance) / 10000;
  }
  preference = clamp(preference, -1, 1);
  add({ affection: 4, comfort: 3, heat: 6 }, preference);
  if (preference < 0) add({ irritation: 8 }, -preference);
  const pace = profile.escalation_profile;
  let firm;
  for (const limit of profile.limits ?? []) {
    if (!classification.hit_limit_ids.includes(limit.id)) continue;
    if (limit.condition === "public" && !scene.public) continue;
    if (
      limit.condition === "pre_threshold" &&
      scene.heat >= (pace?.threshold_points ?? 100)
    )
      continue;
    discover(limit.id, campaign.discovered_limits);
    add(balance.limits[limit.severity]);
    if (limit.severity === "firm") firm = limit;
  }

  const positive =
    (0.6 + (effort + personalization) / 250) *
    (1 + openness / 400) *
    (1 + preference / 3);
  const negative = (1 + sensitivity / 200) * (1 - patience / 300);
  for (const key of Object.keys(mood)) {
    const amount = delta[key] ?? 0;
    const conflict = key === "irritation" || key === "resentment";
    const factor = conflict
      ? amount < 0
        ? 1 + forgiveness / 200
        : negative
      : positive;
    mood[key] = round(clamp(mood[key] + amount * factor, 0));
  }
  const conflictFactor = Math.max(0.4, 1 - mood.irritation / 100);
  const trustFactor = Math.max(0.25, 1 - mood.resentment / 100);
  const heatFactor = clamp(
    0.55 + clamp(bond.comfort, -50) / 250 + clamp(bond.trust, -50) / 400,
    0.45,
    1.35,
  );
  const gate = profile.bond_gate ?? {};
  const ready =
    bond.comfort >= (gate.threshold_comfort ?? 15) &&
    bond.trust >= (gate.threshold_trust ?? 10);
  const threshold = pace?.threshold_points ?? 100;
  const tiers =
    pace?.milestones?.map((m) => m.at) ??
    balance.tiers.map((at) => (threshold * at) / 100);
  const gain =
    delta.heat > 0 ? positive * conflictFactor * heatFactor : negative;
  // Slow crossing the threshold without ever requiring a particular choice.
  const brake =
    !ready && delta.heat > 0 && scene.heat + delta.heat * gain >= threshold
      ? 0.75
      : 1;
  scene.heat = round(
    clamp(scene.heat + delta.heat * gain * brake, 0, Math.max(0, ...tiers)),
  );
  scene.tier = 1;
  for (const at of tiers.slice(1)) {
    if (scene.heat < at) break;
    scene.tier++;
  }
  let impact = 0;
  for (const key of Object.keys(bond)) {
    const amount = delta[key] ?? 0;
    const factor =
      amount > 0
        ? positive * conflictFactor * (key === "trust" ? trustFactor : 1)
        : negative;
    const next = round(clamp(bond[key] + amount * factor));
    impact = Math.max(impact, round(Math.abs(next - bond[key])));
    bond[key] = next;
  }
  const summary = classification.memory_summary.trim() || firm?.label;
  const major = !!firm || impact >= balance.major;
  if (summary && (major || classification.memory_worthy)) {
    const ts = scene.clock + scene.turn;
    const memories = campaign.memories;
    memories.push({
      id: "memory_" + ts,
      summary: Array.from(summary).slice(0, 180).join(""),
      tag: tags[0] ?? "generic_filler",
      turn: scene.turn,
      impact_modifier: major ? 2 : 1,
      ts,
    });
    if (memories.length > 12) {
      const oldestMinor = memories.findIndex((m) => m.impact_modifier === 1);
      memories.splice(Math.max(0, oldestMinor), 1);
    }
  }
  const actions = available({ campaign, scene }, profile);
  const previous = available(state, profile);
  return {
    campaign,
    scene,
    satiated_tags,
    newly_discovered,
    available_special_actions: actions,
    newly_unlocked_actions: actions.filter((a) => !previous.includes(a)),
  };
}

const leak =
  /[\p{N}]|(?:^|[^a-z])(?:affection|trust|respect|comfort|familiarity|irritation|resentment|amusement|engagement|heat|assertiveness|playfulness|tempo|cool|warm|simmer|ignite|blaze|scorch|inferno|tiers?|scores?|points?)(?![a-z])/iu;
function safeText(text) {
  const clean = text.normalize("NFKC").trim();
  return leak.test(clean) ? "" : clean;
}
function memories(campaign) {
  return [...campaign.memories]
    .sort((a, b) => b.impact_modifier - a.impact_modifier || b.ts - a.ts)
    .map((m) => safeText(m.summary))
    .filter(Boolean);
}

export function deriveRelationshipSummary(state, profile) {
  const { campaign, scene } = state;
  const { affection, trust, respect, comfort } = campaign.bond;
  const { irritation, resentment, amusement, engagement } = scene.mood;
  const { assertiveness, playfulness, tempo } = scene.dynamics;
  const rules = [
    [resentment >= 35 && affection >= 25, "Love-Hate Tension"],
    [resentment >= 30 || trust <= -15, "Fractured Trust"],
    [trust >= 35 && comfort >= 30 && playfulness >= 25, "Partners in Crime"],
    [trust >= 40 && comfort >= 35, "Close Confidants"],
    [respect >= 25 && assertiveness >= 20, "Friendly Rivals"],
    [affection >= 30 && scene.tier >= 3, "Magnetic Tension"],
    [playfulness >= 15 && affection >= 10, "Playful Sparks"],
    [comfort + trust >= 10, "Cautious Rapport"],
    [scene.turn > 0 || campaign.familiarity > 0, "Guarded Curiosity"],
    [true, "Strangers"],
  ];
  const archetype = rules.find(([active]) => active)[1];
  const mood_badges = [];
  if (irritation >= 5)
    mood_badges.push(
      irritation >= 25 ? "Irritated" : "Slightly irritated (fading)",
    );
  if (resentment >= 8) mood_badges.push("Still hurt");
  if (amusement >= 8) mood_badges.push("Amused");
  if (engagement >= 10) mood_badges.push("Engaged");
  const posture =
    trust < 0 || comfort < 0
      ? "They keep their guard up"
      : comfort >= 25 && trust >= 20
        ? "They feel safe speaking freely"
        : comfort + trust >= 10
          ? "They are beginning to open up"
          : "They are still sizing you up";
  const style =
    playfulness >= 15
      ? "trading playful asides"
      : assertiveness >= 15
        ? "taking the lead"
        : tempo >= 10
          ? "picking up the pace"
          : "letting the conversation unfold";
  const feeling =
    irritation >= 5
      ? "despite a prickly edge"
      : resentment >= 8
        ? "despite lingering hurt"
        : amusement >= 8
          ? "with a barely hidden smile"
          : engagement >= 10
            ? "with keen interest"
            : "at their own pace";
  const memory = memories(campaign)[0];
  let narrative = posture + ", " + style + " " + feeling + ".";
  if (memory)
    narrative +=
      " What stays with them — " + memory.replace(/[.!?]+$/, "") + ".";
  const preference_chips = (profile.preferences ?? []).map((p) =>
    !p.hidden || campaign.discovered_preferences.includes(p.id)
      ? p.label + " ✓"
      : "???",
  );
  const need =
    scene.need_hits >= 2
      ? profile.need_pool?.find((n) => n.id === scene.tonights_need)?.label
      : null;
  return {
    archetype,
    narrative,
    mood_badges,
    preference_chips,
    need: need ?? null,
    action_chips: available(state, profile).map((a) => a.label),
  };
}

export function compileBehaviorPrompt(state, profile) {
  const { narrative } = deriveRelationshipSummary(state, profile);
  const parts = [
    "Stay in character.",
    narrative.split(" What stays with them")[0],
  ];
  for (const memory of memories(state.campaign).slice(0, 3))
    parts.push("Recall: " + memory);
  for (const action of available(state, profile)) {
    const beat = safeText(action.prompt_beat);
    if (beat) parts.push("Story beat: " + beat);
  }
  return parts.join("\n");
}
