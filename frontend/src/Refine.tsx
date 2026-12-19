import { useState } from "react";
import { Check, X, WandSparkles } from "lucide-react";
import { Context, Row, Provider, api, pretty, enc, title, useLoad } from "./ui";

export type Change = { path: string; before: unknown; after: unknown };
export function applyChanges(card: Row, changes: Change[]) {
  const next = structuredClone(card);
  for (const change of changes) {
    const keys = change.path.split(".");
    const last = keys.pop()!;
    let obj = next;
    for (const key of keys) obj = obj[key] ??= {};
    obj[last] = change.after;
  }
  return next;
}

export function Execution({ result, cfg }: { result?: Row; cfg: Row }) {
  if (!result) return null;
  const name = cfg.llm_providers.find(
    (p: Row) => p.id === result.provider_used,
  )?.name;
  return (
    <span
      className={"execution " + (result.fallback_from ? "fallback" : "")}
      title={result.fallback_reason || ""}
    >
      {result.fallback_from && "Fallback → "}
      {name} · {(result.latency_ms / 1000).toFixed(1)}s
      {result.fallback_from && " · " + result.fallback_reason}
    </span>
  );
}

const sections = {
  generate_tier_actions: "7-tier repertoire",
  generate_wardrobe_and_arc: "Wardrobe & arc",
  sharpen_takeover_and_pacing: "Takeover & pacing tone",
  sharpen_voice_and_greetings: "Voice & greetings polish",
  add_deep_flavor_lorebook: "Deep lorebook entry",
  use_taste_rules: "Apply active taste rules",
};
export type Preset = { id: string; label: string; text: string };
export const presets: Preset[] = [
  {
    id: "deep_overhaul",
    label: "Deep Character Overhaul",
    text: "Elevate this initial draft into a vivid, high-craft character card with distinct voice, sensory atmosphere, rich wardrobe, sharp two-gear pacing, and a detailed lorebook entry.",
  },
  {
    id: "bold_unfiltered",
    label: "Bold & Unfiltered",
    text: "Make her candid, witty, and unapologetically direct with zero clichés—sharp banter, high energy, and fearless momentum once the threshold turns.",
  },
  {
    id: "slow_burn_assertive",
    label: "Slow-Burn Assertive",
    text: "Sharpen the opening banter into witty, high-voltage psychological tension, then flip decisively into commanding, proactive initiative with zero hesitation once she decides to act.",
  },
  {
    id: "playful_power",
    label: "Playful / Power-Dynamic",
    text: "Lean into teasing banter, playful defiance, and push-pull power dynamics—challenging {{user}} until she either takes charge or dares them to match her intensity.",
  },
  {
    id: "unconventional_stakes",
    label: "Unconventional / High-Stakes",
    text: "Amplify unconventional motivations, high-stakes tension, and bold risk-taking—layered motives, unpredictable turns, and decisive upper-tier escalation.",
  },
];
export function display(value: unknown) {
  return typeof value === "string" ? value || "—" : pretty(value);
}
export function fieldLabel(path: string) {
  if (path === "data.first_mes") return "First message";
  const parts = path.replace(/^data\.(extensions\.)?/, "").split(".");
  return parts
    .map((p) => (/^\d+$/.test(p) ? String(Number(p) + 1) : title(p)))
    .join(" / ");
}
export function Refine({
  ctx,
  card,
  roster = false,
  initialProvider,
  close,
  apply,
}: {
  ctx: Context;
  card: Row;
  roster?: boolean;
  initialProvider?: string;
  close: () => void;
  apply: (card: Row, meta: Row) => void;
}) {
  const activePresets = useLoad<Preset[]>("drafter/presets") || presets;
  const [provider, choose] = useState(
    initialProvider || ctx.cfg.routing.drafter_pass_4_provider_id,
  );
  const [flags, update] = useState<Record<string, boolean>>(
    Object.fromEntries(Object.keys(sections).map((k) => [k, true])),
  );
  const [note, write] = useState(""),
    [busy, wait] = useState(false);
  const [result, set] = useState<Row>(),
    [selected, toggle] = useState<string[]>([]);
  async function generate() {
    wait(true);
    set(undefined);
    try {
      const response = await api(
        roster
          ? "characters/" + enc(ctx.name) + "/local-refine"
          : "drafter/step/4",
        "POST",
        { card, provider_id: provider, local_direction_note: note, ...flags },
      );
      set(response);
      toggle(response.proposed_changes.map((change: Change) => change.path));
    } finally {
      wait(false);
    }
  }
  const changes: Change[] = result?.proposed_changes || [];
  return (
    <div className="overlay modal">
      <section
        role="dialog"
        aria-label="Deep refinement"
        className="panel stack review"
      >
        <div className="between">
          <h3>
            <WandSparkles />
            Deep refinement · {card.data.name}
          </h3>
          <button title="Close" onClick={close}>
            <X />
          </button>
        </div>
        <fieldset disabled={busy}>
          <Provider
            cfg={ctx.cfg}
            value={provider}
            label="Pass 4 provider"
            onChange={(v) => {
              choose(v);
              set(undefined);
            }}
          />
        </fieldset>
        <div className="grid">
          {Object.entries(sections).map(([key, label]) => (
            <label key={key}>
              <input
                type="checkbox"
                disabled={busy}
                checked={flags[key]}
                onChange={(e) => {
                  update({ ...flags, [key]: e.target.checked });
                  set(undefined);
                }}
              />
              {label}
            </label>
          ))}
        </div>
        <div className="stack presets">
          <small>Quick direction presets (click to fill or append)</small>
          <div className="row wrap">
            {activePresets.map((p) => (
              <button
                key={p.id}
                type="button"
                disabled={busy}
                onClick={() =>
                  write((cur) =>
                    cur.trim() && !cur.includes(p.text)
                      ? cur.trim() + "\n" + p.text
                      : p.text,
                  )
                }
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>
        <label>
          Local direction note
          <textarea
            value={note}
            disabled={busy}
            rows={4}
            placeholder="Describe specific dynamic, tone, pacing flavor, or click a preset above…"
            onChange={(e) => write(e.target.value)}
          />
        </label>
        <div className="between">
          <Execution result={result} cfg={ctx.cfg} />
          <button
            className="primary"
            disabled={
              busy ||
              !Object.entries(flags).some(
                ([k, v]) => k !== "use_taste_rules" && v,
              )
            }
            onClick={generate}
          >
            <WandSparkles />
            {busy
              ? "Refining…"
              : result
                ? "Re-run refinement"
                : "Propose changes"}
          </button>
        </div>
        {result && (
          <>
            <div className="between">
              <b>
                {selected.length} of {changes.length} changes selected
              </b>
              <button
                onClick={() =>
                  toggle(selected.length ? [] : changes.map((c) => c.path))
                }
              >
                {selected.length ? "Deselect all" : "Select all"}
              </button>
            </div>
            {changes.map(({ path, before, after }) => (
              <section className="subpanel stack" key={path}>
                <label>
                  <input
                    type="checkbox"
                    checked={selected.includes(path)}
                    onChange={(e) =>
                      toggle(
                        e.target.checked
                          ? [...selected, path]
                          : selected.filter((p) => p !== path),
                      )
                    }
                  />
                  {fieldLabel(path)}
                </label>
                <div className="grid diff">
                  <div>
                    <small>Before</small>
                    <pre>{display(before)}</pre>
                  </div>
                  <div>
                    <small>After</small>
                    <pre>{display(after)}</pre>
                  </div>
                </div>
              </section>
            ))}
            <div className="reviewfoot">
              <button
                className="primary"
                disabled={roster && !selected.length}
                onClick={() =>
                  apply(
                    applyChanges(
                      card,
                      changes.filter((c) => selected.includes(c.path)),
                    ),
                    { ...result, requestedProvider: provider },
                  )
                }
              >
                <Check />
                {!selected.length && !roster
                  ? "Keep current draft"
                  : "Apply selected changes"}
              </button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
