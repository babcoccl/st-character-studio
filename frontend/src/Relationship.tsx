import { useState, type ReactNode } from "react";
import { Handshake, Plus, Trash2, Unlock } from "lucide-react";
import { Input, Row, title } from "./ui";
import {
  createInitialCampaignState,
  createInitialSceneState,
  deriveRelationshipSummary,
  INTERACTION_TAGS,
  stepTurn,
  type RelationshipProfile,
  type Summary,
  type State,
} from "../../packages/bond-engine/bond_engine.js";

export function RelationshipSummary({
  heading,
  summary,
  actions = summary.action_chips,
  details,
}: {
  heading: string;
  summary: Summary;
  actions?: string[];
  details: Row;
}) {
  return (
    <section className="panel stack relationship-summary">
      <h3>
        <Handshake />
        {heading}
      </h3>
      <h2 className="gold">{summary.archetype}</h2>
      <p>{summary.narrative}</p>
      <div className="row wrap">
        {summary.mood_badges.map((m) => (
          <span className="badge l1" key={m}>
            {m}
          </span>
        ))}
        {summary.need && <span className="badge l2">{summary.need}</span>}
        {summary.preference_chips.map((p, i) => (
          <span key={i} className="badge">
            {p}
          </span>
        ))}
      </div>
      {actions.map((a, i) => (
        <span className="badge l2" key={i}>
          <Unlock size={12} /> New possibility · {a}
        </span>
      ))}
      <details>
        <summary>Details / Debug</summary>
        {details.hidden_total != null && (
          <p>
            Hidden preferences discovered · {details.discovered_count} /{" "}
            {details.hidden_total}
          </p>
        )}
        {details.memories?.map((m: Row) => (
          <p key={m.id}>{m.summary}</p>
        ))}
        <pre>
          {JSON.stringify(
            { campaign: details.campaign, scene: details.scene },
            null,
            2,
          )}
        </pre>
      </details>
    </section>
  );
}

function Preview({ profile }: { profile: RelationshipProfile }) {
  const [moves, setMoves] = useState<string[]>([]);
  const campaign = createInitialCampaignState(profile);
  let state: State = {
    campaign,
    scene: createInitialSceneState(profile, campaign, () => 0),
  };
  for (const tag of moves) {
    state = stepTurn(state, profile, {
      tags: [tag],
      hit_preference_ids: [],
      hit_limit_ids: [],
      effort: 70,
      personalization: 70,
      dynamic_shift: {
        assertiveness: 2,
        playfulness: tag === "witty_banter" ? 8 : 0,
        tempo: 2,
      },
      memory_worthy: false,
      memory_summary: "",
    });
  }
  return (
    <div className="stack relationship-preview">
      <RelationshipSummary
        heading="Live preview"
        summary={deriveRelationshipSummary(state, profile)}
        details={state}
      />
      <div className="row wrap">
        {[
          "active_listening",
          "witty_banter",
          "interruption",
          "sincere_apology",
        ].map((tag) => (
          <button key={tag} onClick={() => setMoves([...moves, tag])}>
            {title(tag)}
          </button>
        ))}
        <button disabled={!moves.length} onClick={() => setMoves([])}>
          Reset preview
        </button>
      </div>
    </div>
  );
}

function Entries<T extends { id: string; label: string }>({
  heading,
  kind,
  items,
  create,
  change,
  children,
}: {
  heading: string;
  kind: string;
  items: T[];
  create: () => Omit<T, "id">;
  change: () => void;
  children: (item: T) => ReactNode;
}) {
  return (
    <section className="panel stack">
      <div className="between">
        <h3>{heading}</h3>
        <button
          onClick={() => {
            items.push({ ...create(), id: crypto.randomUUID() } as T);
            change();
          }}
        >
          <Plus size={15} /> Add {kind}
        </button>
      </div>
      {items.map((item, index) => (
        <div className="subpanel stack" key={item.id}>
          <div className="between">
            <b>{title(kind)}</b>
            <button
              aria-label={"Remove " + item.label}
              onClick={() => {
                items.splice(index, 1);
                change();
              }}
            >
              <Trash2 size={15} />
            </button>
          </div>
          <div className="grid">
            <Input obj={item} k="label" change={change} />
            {children(item)}
          </div>
        </div>
      ))}
    </section>
  );
}

export function Relationship({
  profile,
  pace,
  change,
}: {
  profile: RelationshipProfile;
  pace: RelationshipProfile["escalation_profile"];
  change: () => void;
}) {
  function range(obj: Row, k: string, min = -100, max = 100) {
    return (
      <Input
        key={k}
        obj={obj}
        k={k}
        change={change}
        min={min}
        max={max}
        type="range"
      />
    );
  }
  function toggle(obj: Row, k: string, label: string) {
    return (
      <label>
        <input
          type="checkbox"
          checked={obj[k]}
          onChange={(e) => {
            obj[k] = e.target.checked;
            change();
          }}
        />
        {label}
      </label>
    );
  }
  return (
    <div className="relationship-layout">
      <div className="stack">
        <section className="panel stack">
          <h3>Temperament</h3>
          <div className="grid">
            {["sensitivity", "forgiveness", "patience", "openness"].map((k) =>
              range(profile.temperament, k),
            )}
          </div>
          <h3>Bond gate</h3>
          <div className="grid">
            {range(profile.bond_gate, "threshold_comfort")}
            {range(profile.bond_gate, "threshold_trust")}
          </div>
        </section>
        <Entries
          heading="Preferences"
          kind="preference"
          items={profile.preferences}
          change={change}
          create={() => ({
            label: "New preference",
            category: "conversation",
            score: 50,
            importance: 50,
            hidden: false,
            min_tier: 1,
          })}
        >
          {(p) => (
            <>
              <Input obj={p} k="category" change={change} />
              {range(p, "score")}
              {range(p, "importance", 0)}
              {range(p, "min_tier", 1, 7)}
              {toggle(p, "hidden", "Hidden / Fog of war")}
            </>
          )}
        </Entries>
        <Entries
          heading="Limits"
          kind="limit"
          items={profile.limits}
          change={change}
          create={() => ({
            label: "New limit",
            severity: "soft" as const,
            condition: "always" as const,
          })}
        >
          {(limit) => (
            <>
              <Input
                obj={limit}
                k="severity"
                options={["soft", "firm"]}
                change={change}
              />
              <Input
                obj={limit}
                k="condition"
                options={["always", "pre_threshold", "public"]}
                change={change}
              />
            </>
          )}
        </Entries>
        <Entries
          heading="Special actions"
          kind="action"
          items={profile.special_actions}
          change={change}
          create={() => ({
            label: "New action",
            prompt_beat: "Share a personal goal.",
            requires: { min_tier: 2, trust: 15, comfort: 10, playfulness: 0 },
            once_per_chat: true,
          })}
        >
          {(action) => (
            <>
              {toggle(action, "once_per_chat", "Once per chat")}
              <Input
                obj={action}
                k="prompt_beat"
                rows={2}
                wide
                change={change}
              />
              {range(action.requires, "min_tier", 1, 7)}
              {["trust", "comfort", "playfulness"].map((k) =>
                range(action.requires, k),
              )}
            </>
          )}
        </Entries>
        <Entries
          heading="Tonight’s mood"
          kind="need"
          items={profile.need_pool}
          change={change}
          create={() => ({ label: "New need", boost_tags: ["shared_humor"] })}
        >
          {(need) => (
            <details className="wide">
              <summary>
                Boost tags · {need.boost_tags.map(title).join(", ")}
              </summary>
              <div className="grid">
                {INTERACTION_TAGS.map((tag) => {
                  const selected = need.boost_tags.includes(tag);
                  return (
                    <label key={tag}>
                      <input
                        type="checkbox"
                        checked={selected}
                        disabled={selected && need.boost_tags.length === 1}
                        onChange={() => {
                          need.boost_tags = selected
                            ? need.boost_tags.filter((t) => t !== tag)
                            : [...need.boost_tags, tag];
                          change();
                        }}
                      />
                      {title(tag)}
                    </label>
                  );
                })}
              </div>
            </details>
          )}
        </Entries>
      </div>
      <Preview profile={{ ...profile, escalation_profile: pace }} />
    </div>
  );
}
