import {
  createInitialCampaignState,
  createInitialSceneState,
  stepTurn,
  compileBehaviorPrompt,
} from "../bond-engine/bond_engine.js";

function profile(role) {
  return {
    escalation_profile: role.escalation_profile,
    ...role.relationship_profile,
  };
}

export function createCampaignTimeline(manifest, rng) {
  const cast = manifest.roles.map((role) => {
    const traits = profile(role);
    const campaign = createInitialCampaignState(traits);
    const scene = createInitialSceneState(traits, campaign, rng);
    return [role.id, { campaign, scene }];
  });
  return {
    campaign_id: manifest.id,
    active_chapter_index: 0,
    chapter_turn: 0,
    total_turn: 0,
    completed_beats: {},
    exit_ready: false,
    exit_reason: "",
    recaps: [],
    cast_states: Object.fromEntries(cast),
    pair_dynamics: manifest.pair_dynamics.map((pair) => ({
      ...pair,
      status: pair.label,
      notes: [],
    })),
  };
}

function currentChapter(timeline, manifest) {
  const chapter = manifest.chapters[timeline.active_chapter_index];
  if (timeline.campaign_id !== manifest.id || !chapter)
    throw new Error("Timeline does not match campaign");
  return chapter;
}

export function stepCampaignTurn(timeline, manifest, judgement) {
  const chapter = currentChapter(timeline, manifest);
  const cast_states = { ...timeline.cast_states };
  const results = [];
  for (const role of manifest.roles) {
    const id = role.id;
    const classification = judgement.per_role_classification?.[id];
    if (
      !classification ||
      !chapter.active_roles.includes(id) ||
      !judgement.active_role_ids?.includes(id)
    )
      continue;
    const result = stepTurn(cast_states[id], profile(role), classification);
    cast_states[id] = { campaign: result.campaign, scene: result.scene };
    results.push([id, result]);
  }

  const completed = completedBeats(timeline, chapter);
  const newly_completed_beats = [];
  for (const index of judgement.completed_beat_indices ?? []) {
    const beat = chapter.beats[index];
    if (
      Number.isInteger(index) &&
      beat &&
      !completed.includes(beat) &&
      !newly_completed_beats.includes(beat)
    )
      newly_completed_beats.push(beat);
  }
  const newly_exit_ready =
    !timeline.exit_ready && judgement.exit_condition_met === true;
  const shift = judgement.pair_shift;
  const pair_dynamics = timeline.pair_dynamics.map((pair) => {
    if (pair.id !== shift?.pair_id) return pair;
    return {
      ...pair,
      status: shift.new_label || pair.status,
      notes: shift.note ? [...pair.notes, shift.note].slice(-4) : pair.notes,
    };
  });
  return {
    timeline: {
      ...timeline,
      chapter_turn: timeline.chapter_turn + 1,
      total_turn: timeline.total_turn + 1,
      cast_states,
      completed_beats: {
        ...timeline.completed_beats,
        [chapter.id]: [...completed, ...newly_completed_beats],
      },
      exit_ready: timeline.exit_ready || newly_exit_ready,
      exit_reason: newly_exit_ready
        ? (judgement.exit_reason ?? "")
        : timeline.exit_reason,
      pair_dynamics,
    },
    newly_completed_beats,
    newly_exit_ready,
    per_role_results: Object.fromEntries(results),
  };
}

export function advanceChapter(timeline, manifest, recapSummary, rng) {
  const { id, number, title } = currentChapter(timeline, manifest);
  const index = timeline.active_chapter_index + 1;
  const next = manifest.chapters[index];
  if (!timeline.exit_ready || !next)
    throw new Error("No chapter ready to advance");
  const cast_states = { ...timeline.cast_states };
  for (const role of manifest.roles) {
    if (!next.active_roles.includes(role.id)) continue;
    const { campaign } = cast_states[role.id];
    const scene = createInitialSceneState(profile(role), campaign, rng);
    cast_states[role.id] = { campaign, scene };
  }
  // Logical timestamps keep replays deterministic, like Bond memories.
  const recap = {
    chapter_id: id,
    number,
    title,
    summary: recapSummary,
    ts: timeline.total_turn,
  };
  return {
    ...timeline,
    active_chapter_index: index,
    chapter_turn: 0,
    exit_ready: false,
    exit_reason: "",
    recaps: [...timeline.recaps, recap],
    cast_states,
  };
}

function completedBeats(timeline, chapter) {
  return Object.hasOwn(timeline.completed_beats, chapter.id)
    ? timeline.completed_beats[chapter.id]
    : [];
}

const pacing = {
  slow_burn: "Let tension build gradually through small choices.",
  steady: "Balance dialogue with steady progress.",
  high_stakes: "Keep the pressure on and choices urgent.",
};

export function compileCampaignPrompt(timeline, manifest) {
  const chapter = currentChapter(timeline, manifest);
  const completed = completedBeats(timeline, chapter);
  const lines = [
    ...timeline.recaps.slice(-3).map((r) => "Previously: " + r.summary),
    "Direct " + chapter.title + " at " + chapter.location + ".",
    "Objective: " + chapter.objective,
    "Pacing: " +
      (pacing[chapter.heat_policy] ?? chapter.heat_policy.replaceAll("_", " ")),
    ...chapter.beats
      .filter((beat) => !completed.includes(beat))
      .map((beat) => "Remaining: " + beat),
  ];
  const names = new Map();
  for (const role of manifest.roles) {
    if (!chapter.active_roles.includes(role.id)) continue;
    names.set(role.id, role.character_name);
    lines.push(
      role.character_name +
        ": " +
        compileBehaviorPrompt(timeline.cast_states[role.id], profile(role)),
    );
  }
  for (const pair of timeline.pair_dynamics) {
    if (!names.has(pair.role_a) || !names.has(pair.role_b)) continue;
    lines.push(
      "Between " +
        names.get(pair.role_a) +
        " and " +
        names.get(pair.role_b) +
        " (" +
        pair.status +
        "): " +
        [pair.tension, ...pair.notes].join(" "),
    );
  }
  // Classifier notes, recaps and authored lore can all carry raw mechanics.
  return lines
    .join("\n")
    .normalize("NFKC")
    .replace(
      /[\p{N}]+|(?<![a-z])(?:affection|trust|respect|comfort|familiarity|irritation|resentment|amusement|engagement|heat|assertiveness|playfulness|tempo|cool|warm|simmer|ignite|blaze|scorch|inferno|tiers?|scores?|points?)(?![a-z])/giu,
      " ",
    )
    .replace(/[ \t]+/g, " ")
    .trim();
}
