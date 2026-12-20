import { useState } from "react";
import { Check, RefreshCw, Undo2, WandSparkles, X } from "lucide-react";
import { Context, Provider, Row, api, enc, notify, title } from "./ui";
import { Change, Execution, display, fieldLabel } from "./Refine";

export const scripts: Record<string, string> = {
  "Witty & Patient":
    "Be witty and patient. Notice details. Give the character space.",
  "Direct & Flirtatious":
    "Be direct and lightly flirtatious. Respect boundaries.",
  "Pushy / Boundary-Tester":
    "Push for an immediate decision. Test whether the character resists pressure.",
};
export const keys = [
  "voice",
  "pacing",
  "initiative",
  "craft",
  "taste",
] as const;
export const RUBRIC: Record<
  (typeof keys)[number],
  { weight: string; source: string; summary: string }
> = {
  voice: {
    weight: "25%",
    source: "LLM judge",
    summary:
      "How distinct, grounded, and faithful to the character's bio, personality, and dialogue style the playtest replies sound.",
  },
  pacing: {
    weight: "25%",
    source: "LLM judge",
    summary:
      "Moves from reserve through rapport and tension to leadership as the relationship progresses. With relationships off, each stage lasts two turns.",
  },
  initiative: {
    weight: "20%",
    source: "LLM judge",
    summary:
      "Takes decisive initiative in character once leadership unlocks, or after turn six with relationships off. Avoids hovering, stalling, permission-seeking, and choice menus.",
  },
  craft: {
    weight: "15%",
    source: "50% code + 50% LLM",
    summary:
      "Half deterministic Python metrics (opening diversity, zero user-echoes, zero tier/point leaks, 160–360 word range) blended 50/50 with LLM prose freshness.",
  },
  taste: {
    weight: "15%",
    source: "LLM judge",
    summary:
      "Honors your active weighted preferences/taste rules (prefer hits and avoid violations weighted by rule strength).",
  },
};

export function scoreDelta(current: number, original: number) {
  return Number((current - original).toFixed(2));
}

export function Delta({
  current,
  original,
}: {
  current: number;
  original: number;
}) {
  return <Trend change={scoreDelta(current, original)} />;
}

export function Trend({ change }: { change: number }) {
  return (
    <span
      className={"delta " + (change > 0 ? "gain" : change < 0 ? "loss" : "")}
    >
      Δ {change > 0 && "+"}
      {change.toFixed(Number.isInteger(change * 10) ? 1 : 2)}
    </span>
  );
}

export function ScoreBars({
  report,
  baseline,
  compact,
}: {
  report: Row;
  baseline?: Record<string, number> | null;
  compact?: boolean;
}) {
  return (
    <div className={compact ? "score-bars compact" : "stack score-bars"}>
      {keys.map((k) => (
        <div
          className="stack baritem"
          key={k}
          title={`${RUBRIC[k].source} (${RUBRIC[k].weight}): ${RUBRIC[k].summary}`}
        >
          <div className="bar">
            <span>
              {title(k)} <small>{RUBRIC[k].weight}</small>
            </span>
            <progress aria-label={title(k)} max={10} value={report.scores[k]} />
            <b>{Number(report.scores[k].toFixed(2))}</b>
            {baseline?.[k] != null && (
              <Delta current={report.scores[k]} original={baseline[k]} />
            )}
          </div>
          {!compact && (
            <small>
              {RUBRIC[k].source} — {RUBRIC[k].summary}
            </small>
          )}
        </div>
      ))}
      <small className="metrics">
        Static Craft <b className="gold">{report.metrics.score}/10</b> · Opening
        diversity {Math.round(report.metrics.opening_diversity * 100)}% ·{" "}
        {report.metrics.parrots} echoes · {report.metrics.leaks} leaks ·{" "}
        {report.metrics.in_range}/{report.turns.length} replies at 160–360 words
        {report.metrics.cliches !== undefined && (
          <>
            {" "}
            · {report.metrics.cliches} clichés ·{" "}
            {report.metrics.question_endings}/{report.turns.length} ?-endings ·{" "}
            {report.metrics.repeated_phrases} repeated phrases
          </>
        )}
      </small>
    </div>
  );
}

export function Feedback({ report }: { report: Row }) {
  return (
    <div className="critique">
      {["strengths", "weaknesses", "suggestions"].map((k) => (
        <div key={k} className={k}>
          <b>{title(k)}</b>
          <p>{report[k].join(" ") || "—"}</p>
        </div>
      ))}
    </div>
  );
}

export function Transcript({ report }: { report: Row }) {
  return (
    <div className="stack">
      {report.greeting}
      {report.turns.map((t: Row, i: number) => (
        <TranscriptTurn key={i} turn={t} index={i} />
      ))}
    </div>
  );
}

export function TranscriptTurn({
  turn: t,
  index: i,
}: {
  turn: Row;
  index: number;
}) {
  return (
    <div className="subpanel">
      <b className="gold">
        {i + 1} · {t.user}
      </b>
      <p>{t.reply}</p>
      <small>
        {t.words} words · {t.latency_ms} ms · {t.lore.join(", ")}
      </small>
    </div>
  );
}

export function toggleTweak(selected: Change[], proposal: Change) {
  const others = selected.filter((c) => c.path !== proposal.path);
  return selected.includes(proposal) ? others : [...others, proposal];
}

export function EvaluationActions({
  ctx,
  report,
  busy,
  regrade,
  onChanged,
  compare,
}: {
  ctx: Context;
  report: Row;
  busy: boolean;
  regrade: () => Promise<void>;
  onChanged?: () => void;
  compare?: boolean;
}) {
  const person = ctx.people.find((p) => p.name === report.character);
  const rounds = person?.tweak_rounds ?? 0;
  const [tweakOpen, setTweakOpen] = useState(false),
    [tweakBusy, setTweakBusy] = useState(false),
    [tweakNote, setTweakNote] = useState(""),
    [tweakProvider, setTweakProvider] = useState(
      ctx.cfg.routing.drafter_pass_4_provider_id,
    ),
    [tweakResult, setTweakResult] = useState<Row>(),
    [tweakSelected, setTweakSelected] = useState<Change[]>([]);
  async function proposeTweaks() {
    setTweakBusy(true);
    setTweakResult(undefined);
    try {
      const res = await api<Row>(
        "grader/runs/" + enc(report.id) + "/tweak",
        "POST",
        {
          note: tweakNote,
          provider_id: tweakProvider,
        },
      );
      setTweakResult(res);
      const proposals: Change[] = res.proposed_changes || [];
      setTweakSelected(proposals.reduce<Change[]>(toggleTweak, []));
      if (!proposals.length) {
        notify("No changes proposed — this card already looks solid.");
      }
    } finally {
      setTweakBusy(false);
    }
  }
  async function updateCard(action: "apply" | "revert", runAgain = false) {
    setTweakBusy(true);
    try {
      await api(
        "characters/" + enc(report.character) + "/" + action + "-tweak",
        "POST",
        action === "apply" ? { changes: tweakSelected } : undefined,
      );
      setTweakOpen(false);
      setTweakResult(undefined);
      setTweakNote("");
      onChanged?.();
      await ctx.refreshRoster();
      notify(
        action === "revert"
          ? "Tweak reverted and PNG synced. Re-grade to score the restored card."
          : runAgain
            ? "Tweak applied and PNG synced. Re-grading…"
            : "Tweak applied and PNG synced.",
      );
      if (runAgain) await regrade();
    } finally {
      setTweakBusy(false);
    }
  }
  const disabled = busy || tweakBusy || !person;
  return (
    <>
      <div className="row wrap grading-actions">
        <button
          className="primary"
          disabled={disabled}
          aria-expanded={tweakOpen}
          onClick={() => setTweakOpen(!tweakOpen)}
        >
          <WandSparkles /> Tweak from evaluation
        </button>
        <button disabled={disabled} onClick={regrade}>
          <RefreshCw /> {compare ? "Re-run & compare" : "Re-grade"}
        </button>
        {person?.can_revert && (
          <button disabled={disabled} onClick={() => updateCard("revert")}>
            <Undo2 /> Revert last tweak
          </button>
        )}
        <small className="badge">Round {rounds}/2</small>
      </div>
      {tweakOpen && (
        <section className="subpanel stack tweak-review">
          <div className="between">
            <h3>Surgical polish · Round {rounds + 1}/2 recommended</h3>
            <button
              className="icon"
              aria-label="Close tweak"
              disabled={tweakBusy}
              onClick={() => setTweakOpen(false)}
            >
              <X />
            </button>
          </div>
          <small>
            Propose 1–3 targeted edits from this evaluation’s weaknesses,
            suggestions and metrics.
          </small>
          {rounds >= 2 && (
            <small className="gold">
              This card has already had {rounds} rounds of polish. More rounds
              risk chasing judge noise.
            </small>
          )}
          <div className="grid">
            <Provider
              cfg={ctx.cfg}
              label="Tweak provider"
              value={tweakProvider}
              onChange={setTweakProvider}
            />
            <label>
              Optional extra focus
              <input
                disabled={tweakBusy}
                placeholder="e.g. ban repeated phrase or slow down turn 4…"
                value={tweakNote}
                onChange={(e) => setTweakNote(e.target.value)}
              />
            </label>
          </div>
          <div className="between">
            <Execution result={tweakResult} cfg={ctx.cfg} />
            <button
              className="primary"
              disabled={tweakBusy || busy}
              onClick={proposeTweaks}
            >
              <WandSparkles size={14} />
              {tweakBusy
                ? "Analyzing report…"
                : tweakResult
                  ? "Re-propose tweaks"
                  : "Propose small tweaks"}
            </button>
          </div>
          {tweakResult && tweakResult.proposed_changes?.length > 0 && (
            <div className="stack">
              {tweakResult.proposed_changes.map(
                (c: Change & { reason?: string }, index: number) => (
                  <div className="panel stack" key={index}>
                    <label>
                      <input
                        type="checkbox"
                        checked={tweakSelected.includes(c)}
                        onChange={() =>
                          setTweakSelected((current) => toggleTweak(current, c))
                        }
                      />
                      <b>{fieldLabel(c.path)}</b>
                    </label>
                    {c.reason && <small className="gold">{c.reason}</small>}
                    <div className="grid diff">
                      <div>
                        <small>Before</small>
                        <pre>{display(c.before)}</pre>
                      </div>
                      <div>
                        <small>After</small>
                        <pre>{display(c.after)}</pre>
                      </div>
                    </div>
                  </div>
                ),
              )}
              <div className="row wrap">
                <button
                  className="primary"
                  disabled={tweakBusy || busy || !tweakSelected.length}
                  onClick={() => updateCard("apply", true)}
                >
                  <Check size={14} />
                  Apply selected &amp; re-grade
                </button>
                <button
                  disabled={tweakBusy || busy || !tweakSelected.length}
                  onClick={() => updateCard("apply")}
                >
                  Apply only
                </button>
              </div>
            </div>
          )}
        </section>
      )}
    </>
  );
}
