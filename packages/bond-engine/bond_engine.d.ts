export const INTERACTION_TAGS: readonly string[];
export interface PreferenceItem {
  id: string;
  label: string;
  category: string;
  score: number;
  importance: number;
  hidden: boolean;
  min_tier?: number;
}
export interface LimitItem {
  id: string;
  label: string;
  severity: "soft" | "firm";
  condition: "always" | "pre_threshold" | "public";
}
export interface SpecialAction {
  id: string;
  label: string;
  prompt_beat: string;
  requires: {
    min_tier?: number;
    trust?: number;
    comfort?: number;
    playfulness?: number;
  };
  once_per_chat: boolean;
}
export interface NeedOption {
  id: string;
  label: string;
  boost_tags: string[];
}
export interface RelationshipProfile {
  temperament: {
    sensitivity: number;
    forgiveness: number;
    patience: number;
    openness: number;
  };
  preferences: PreferenceItem[];
  limits: LimitItem[];
  special_actions: SpecialAction[];
  need_pool: NeedOption[];
  bond_gate: { threshold_trust: number; threshold_comfort: number };
  escalation_profile?: {
    threshold_points?: number;
    milestones?: { at: number }[];
    baseline_buckets?: Record<string, number>;
  };
}
export type Profile = Partial<RelationshipProfile>;
export type Dynamics = {
  assertiveness: number;
  playfulness: number;
  tempo: number;
};
export interface Classification {
  tags: string[];
  hit_preference_ids: string[];
  hit_limit_ids: string[];
  effort: number;
  personalization: number;
  dynamic_shift: Dynamics;
  memory_worthy: boolean;
  memory_summary: string;
}
export interface Campaign {
  bond: { affection: number; trust: number; respect: number; comfort: number };
  familiarity: number;
  discovered_preferences: string[];
  discovered_limits: string[];
  memories: {
    id: string;
    summary: string;
    tag: string;
    turn: number;
    impact_modifier: number;
    ts: number;
  }[];
}
export interface Scene {
  heat: number;
  tier: number;
  turn: number;
  public: boolean;
  clock: number;
  mood: {
    irritation: number;
    resentment: number;
    amusement: number;
    engagement: number;
  };
  dynamics: Dynamics;
  satiation: string[][];
  fired_actions: string[];
  need_hits: number;
  tonights_need: string | null;
}
export interface State {
  campaign: Campaign;
  scene: Scene;
}
export interface TurnResult extends State {
  satiated_tags: string[];
  newly_discovered: string[];
  available_special_actions: SpecialAction[];
  newly_unlocked_actions: SpecialAction[];
}
export interface Summary {
  archetype: string;
  narrative: string;
  mood_badges: string[];
  preference_chips: string[];
  need: string | null;
  action_chips: string[];
}
export function createInitialCampaignState(profile: Profile): Campaign;
export function createInitialSceneState(
  profile: Profile,
  campaign: Campaign,
  rng?: () => number,
): Scene;
export function stepTurn(
  state: State,
  profile: Profile,
  classification: Classification,
): TurnResult;
export function fireSpecialAction(
  state: State,
  profile: Profile,
  id: string,
): State;
export function deriveRelationshipSummary(
  state: State,
  profile: Profile,
): Summary;
export function compileBehaviorPrompt(state: State, profile: Profile): string;
