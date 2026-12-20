import type {
  Profile,
  State,
  Classification,
  TurnResult,
} from "../bond-engine/bond_engine.js";

export interface Role {
  id: string;
  character_name: string;
  relationship_profile?: Profile;
  escalation_profile?: Profile["escalation_profile"];
}
export interface Chapter {
  id: string;
  number: number;
  title: string;
  location: string;
  objective: string;
  active_roles: string[];
  beats: string[];
  exit_condition: string;
  heat_policy: string;
}
export interface Pair {
  id: string;
  role_a: string;
  role_b: string;
  label: string;
  tension: string;
}
export interface Manifest {
  id: string;
  title: string;
  roles: Role[];
  chapters: Chapter[];
  pair_dynamics: Pair[];
}
export interface Timeline {
  campaign_id: string;
  active_chapter_index: number;
  chapter_turn: number;
  total_turn: number;
  completed_beats: Record<string, string[]>;
  exit_ready: boolean;
  exit_reason: string;
  recaps: {
    chapter_id: string;
    number: number;
    title: string;
    summary: string;
    ts: number;
  }[];
  cast_states: Record<string, State>;
  pair_dynamics: (Pair & { status: string; notes: string[] })[];
}
export interface TurnJudgement {
  active_role_ids?: string[];
  per_role_classification?: Record<string, Classification>;
  completed_beat_indices?: number[];
  exit_condition_met?: boolean;
  exit_reason?: string;
  pair_shift?: { pair_id: string; new_label?: string; note: string };
}
export function createCampaignTimeline(
  manifest: Manifest,
  rng?: () => number,
): Timeline;
export function stepCampaignTurn(
  timeline: Timeline,
  manifest: Manifest,
  judgement: TurnJudgement,
): {
  timeline: Timeline;
  newly_completed_beats: string[];
  newly_exit_ready: boolean;
  per_role_results: Record<string, TurnResult>;
};
export function advanceChapter(
  timeline: Timeline,
  manifest: Manifest,
  recapSummary: string,
  rng?: () => number,
): Timeline;
export function compileCampaignPrompt(
  timeline: Timeline,
  manifest: Manifest,
): string;
