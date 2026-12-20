// Test harness shared by Vitest and the Python parity test.
import {
  createInitialCampaignState,
  createInitialSceneState,
  stepTurn,
  deriveRelationshipSummary,
  compileBehaviorPrompt,
} from "./bond_engine.js";

export function replay({ profile, base, turns }) {
  const campaign = createInitialCampaignState(profile);
  let state = {
    campaign,
    scene: createInitialSceneState(profile, campaign, () => 0),
  };
  state.scene.public = true;
  return turns.map((turn) => {
    state = stepTurn(state, profile, { ...base, ...turn });
    return {
      state,
      summary: deriveRelationshipSummary(state, profile),
      prompt: compileBehaviorPrompt(state, profile),
    };
  });
}
