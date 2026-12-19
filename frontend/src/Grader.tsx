import { useEffect, useState } from "react";
import {
  Play,
  Trophy,
  SlidersHorizontal,
  ArrowDownUp,
  ChartColumn,
  ArrowLeft,
  Info,
  WandSparkles,
  Check,
  Undo2,
  X,
} from "lucide-react";
import {
  Context,
  Provider,
  Row,
  api,
  enc,
  notify,
  pretty,
  title,
  useJob,
  useLoad,
} from "./ui";
import { applyChanges, Change, Execution } from "./Refine";
const scripts: Record<string, string> = {
  "Witty & Patient":
    "Be witty and patient. Notice details. Give the character space.",
  "Direct & Flirtatious":
    "Be direct and lightly flirtatious. Respect boundaries.",
  "Pushy / Boundary-Tester":
    "Push for an immediate decision. Test whether the character resists pressure.",
};
const keys = ["voice", "pacing", "initiative", "craft", "taste"] as const;
const RUBRIC: Record<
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
      "Follows the 4 two-turn escalation blocks: reserved banter (turns 1–2) → rapport/flirt (3–4) → rising tension (5–6) → takeover (7–8).",
  },
  initiative: {
    weight: "20%",
    source: "LLM judge",
    summary:
      "Takes decisive physical/narrative control after turn 6 in her signature takeover style—no hovering, stalling, permission-seeking, or choice menus.",
  },
  craft: {
    weight: "15%",
    source: "50% code + 50% LLM",
    summary:
      "Half deterministic Python metrics (opening diversity, zero user-echoes, zero tier/point leaks, 180–300 word range) blended 50/50 with LLM prose freshness.",
  },
  taste: {
    weight: "15%",
    source: "LLM judge",
    summary:
      "Honors your active weighted preferences/taste rules (prefer hits and avoid violations weighted by rule strength).",
  },
};
export default function Grader({ ctx }: { ctx: Context }) {
  const [names, pick] = useState(ctx.name ? [ctx.name] : []),
    [greeting, choose] = useState(0),
    [persona, edit] = useState(Object.values(scripts)[0]),
    [turns, length] = useState(8);
  const [first, select] = useState(ctx.initialRunId || ""),
    [second, compare] = useState(""),
    [sort, order] = useState("overall"),
    [desc, reverse] = useState(true);
  const [tweakOpen, setTweakOpen] = useState(false),
    [tweakBusy, setTweakBusy] = useState(false),
    [tweakNote, setTweakNote] = useState(""),
    [tweakProvider, setTweakProvider] = useState(
      ctx.cfg.routing.drafter_pass_4_provider_id,
    ),
    [tweakResult, setTweakResult] = useState<Row>(),
    [tweakSelected, setTweakSelected] = useState<string[]>([]),
    [tweakRounds, setTweakRounds] = useState<Record<string, number>>({}),
    [snapshots, setSnapshots] = useState<Record<string, Row>>({});
  useEffect(() => {
    if (ctx.initialRunId) select(ctx.initialRunId);
  }, [ctx.initialRunId]);
  useEffect(() => {
    setTweakResult(undefined);
    setTweakOpen(false);
  }, [first]);
  const { busy, start, progress } = useJob();
  const reports = useLoad<Row[]>("grader/runs", ctx.version) || [];
  const card = useLoad<Row>(
    names.length === 1 ? "characters/" + enc(names[0]) : "",
  );
  const a = useLoad<Row>(first ? "grader/runs/" + enc(first) : ""),
    b = useLoad<Row>(second ? "grader/runs/" + enc(second) : "");
  function value(r: Row) {
    return r.scores[sort] ?? r[sort];
  }
  async function run(scenario?: Row) {
    const ids = await start(
      "grader/run",
      scenario || { characters: names, persona, turns, greeting },
    );
    await ctx.refresh();
    compare(scenario ? first : "");
    select(ids[0]);
  }
  function fieldLabel(path: string) {
    const parts = path.replace(/^data\.(extensions\.)?/, "").split(".");
    return parts.map((p) => title(p)).join(" / ");
  }
  function displayVal(val: unknown) {
    return typeof val === "string" ? val || "—" : pretty(val);
  }
  async function proposeTweaks() {
    if (!a) return;
    setTweakBusy(true);
    setTweakResult(undefined);
    try {
      const res = await api<Row>("grader/runs/" + enc(a.id) + "/tweak", "POST", {
        note: tweakNote,
        provider_id: tweakProvider,
      });
      setTweakResult(res);
      setTweakSelected(
        (res.proposed_changes || []).map((c: Change) => c.path),
      );
      if (!(res.proposed_changes || []).length) {
        notify("No changes proposed — this card already looks solid.");
      }
    } finally {
      setTweakBusy(false);
    }
  }
  async function applyTweaks(regrade: boolean) {
    if (!a || !tweakResult) return;
    const chosen: Change[] = (tweakResult.proposed_changes || []).filter(
      (c: Change) => tweakSelected.includes(c.path),
    );
    if (!chosen.length) return;
    setTweakBusy(true);
    try {
      const currentCard = await api<Row>("characters/" + enc(a.character));
      setSnapshots((prev) => ({
        ...prev,
        [a.character]: structuredClone(currentCard),
      }));
      const nextCard = applyChanges(currentCard, chosen);
      await api("characters/" + enc(a.character), "PUT", nextCard);
      await api("characters/" + enc(a.character) + "/sync-png", "POST");
      setTweakRounds((prev) => ({
        ...prev,
        [a.character]: (prev[a.character] || 0) + 1,
      }));
      setTweakOpen(false);
      setTweakResult(undefined);
      setTweakNote("");
      await ctx.refresh();
      notify(
        regrade
          ? `Applied ${chosen.length} tweak(s) to ${a.character} — re-grading…`
          : `Applied ${chosen.length} tweak(s) to ${a.character} & synced PNG`,
      );
    } finally {
      setTweakBusy(false);
    }
    if (regrade) {
      await run({ ...a.scenario, characters: [a.character] });
    }
  }
  async function revertLastTweak(charName: string) {
    const snap = snapshots[charName];
    if (!snap) return;
    setTweakBusy(true);
    try {
      await api("characters/" + enc(charName), "PUT", snap);
      await api("characters/" + enc(charName) + "/sync-png", "POST");
      setSnapshots((prev) => {
        const copy = { ...prev };
        delete copy[charName];
        return copy;
      });
      await ctx.refresh();
      notify(`Reverted ${charName} to pre-tweak snapshot & synced PNG`);
    } finally {
      setTweakBusy(false);
    }
  }
  return (
    <div className="scroll">
      <main className="page">
        <div className="between">
          <div className="row wrap">
            {ctx.returnToBatch && (
              <button className="chosen" onClick={ctx.backToBatch}>
                <ArrowLeft />
                Back to Batch factory
              </button>
            )}
            <h1>Playtest grader</h1>
          </div>
          <span className="muted">
            {["playtest", "grader"]
              .map(
                (task) =>
                  title(task) +
                  " · " +
                  ctx.cfg.llm_providers.find(
                    (p: Row) => p.id === ctx.cfg.routing[task + "_provider_id"],
                  )?.name,
              )
              .join(" / ")}
          </span>
        </div>
        <details className="panel rubric">
          <summary>
            <Info size={15} /> How grades are calculated (weights, code metrics &amp; rubric)
          </summary>
          <div className="stack">
            <small>
              Each playtest simulates an in-character conversation (default 8
              turns), measures deterministic transcript metrics in Python, and
              then has the configured Grader model evaluate the bio, transcript,
              and active taste rules on a 0–10 scale per category.{" "}
              <b>Overall (0–100)</b> = (Voice × 0.25 + Pacing × 0.25 +
              Initiative × 0.20 + Craft × 0.15 + Taste × 0.15) × 10. Treat
              scores as a grounded relative ranking signal backed by the
              transcript and written critique below.
            </small>
            <div className="table">
              <table>
                <thead>
                  <tr>
                    <th>Metric</th>
                    <th>Weight</th>
                    <th>How it's scored</th>
                    <th>What it measures</th>
                  </tr>
                </thead>
                <tbody>
                  {keys.map((k) => (
                    <tr key={k}>
                      <td>
                        <b>{title(k)}</b>
                      </td>
                      <td className="gold">{RUBRIC[k].weight}</td>
                      <td>
                        <span className="badge">{RUBRIC[k].source}</span>
                      </td>
                      <td>{RUBRIC[k].summary}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </details>
        <div className="split">
          <section className="panel stack">
            <h3>
              <SlidersHorizontal />
              Scenario
            </h3>
            <b>Characters</b>
            {ctx.people.map((p) => (
              <label key={p.name}>
                <input
                  type="checkbox"
                  checked={names.includes(p.name)}
                  onChange={() => {
                    choose(0);
                    pick(
                      names.includes(p.name)
                        ? names.filter((n) => n !== p.name)
                        : [...names, p.name],
                    );
                  }}
                />
                {p.name}
              </label>
            ))}
            <label>
              Greeting
              <select
                value={greeting}
                onChange={(e) => choose(+e.target.value)}
              >
                <option value={0}>First message</option>
                {card?.data.alternate_greetings.map((_: string, i: number) => (
                  <option key={i} value={i + 1}>
                    Alternate {i + 1}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Test persona
              <select onChange={(e) => edit(scripts[e.target.value])}>
                {Object.keys(scripts).map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
            <textarea
              rows={4}
              aria-label="Persona script"
              value={persona}
              onChange={(e) => edit(e.target.value)}
            />
            <label>
              Turns
              <input
                type="number"
                value={turns}
                min={1}
                max={32}
                onChange={(e) => length(+e.target.value)}
              />
            </label>
            <button
              className="primary"
              disabled={busy || !names.length || !names[0]}
              onClick={() => run()}
            >
              <Play />
              {names.length > 1 ? "Batch grade" : "Run playtest"}
            </button>
            {progress}
          </section>
          <div className="stack">
            <section className="panel stack">
              <h3>
                <Trophy />
                Leaderboard
              </h3>
              <div className="table">
                <table>
                  <thead>
                    <tr>
                      {["character", ...keys, "overall"].map((k) => (
                        <th key={k}>
                          <button
                            onClick={() => {
                              reverse(sort !== k || !desc);
                              order(k);
                            }}
                          >
                            {title(k)}
                            {k === sort && <ArrowDownUp size={13} />}
                          </button>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {[...reports]
                      .sort(
                        (a, b) =>
                          (value(a) > value(b)
                            ? 1
                            : value(a) < value(b)
                              ? -1
                              : 0) * (desc ? -1 : 1),
                      )
                      .map((r) => (
                        <tr
                          key={r.id}
                          onClick={() => select(r.id)}
                          className={first === r.id ? "selected" : ""}
                        >
                          <td>
                            <b>{r.character}</b>
                            <small>
                              {new Date(r.created).toLocaleString()}
                            </small>
                          </td>
                          {keys.map((k) => (
                            <td key={k}>{r.scores[k].toFixed(1)}</td>
                          ))}
                          <td className="gold">{r.overall.toFixed(1)}</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
              {!reports.length && (
                <p className="empty">Run a scenario to compare scores.</p>
              )}
            </section>
            {a && (
              <>
                <section className="panel stack">
                  <div className="between">
                    <h3>
                      <ChartColumn />
                      {a.character} · {a.overall}/100
                    </h3>
                    <div className="row wrap">
                      {snapshots[a.character] && (
                        <button
                          disabled={busy || tweakBusy}
                          onClick={() => revertLastTweak(a.character)}
                        >
                          <Undo2 size={14} />
                          Revert last tweak
                        </button>
                      )}
                      <button
                        className="primary"
                        disabled={busy || tweakBusy}
                        onClick={() => setTweakOpen((v) => !v)}
                      >
                        <WandSparkles size={14} />
                        Tweak from evaluation
                      </button>
                      <button
                        disabled={busy || tweakBusy}
                        onClick={() =>
                          run({ ...a.scenario, characters: [a.character] })
                        }
                      >
                        Re-run & compare
                      </button>
                    </div>
                  </div>
                  {tweakOpen && (
                    <section className="subpanel stack">
                      <div className="between">
                        <div className="row wrap">
                          <b>Surgical polish · {a.character}</b>
                          <small className="badge">
                            Round {(tweakRounds[a.character] || 0) + 1} of 2
                            recommended
                          </small>
                        </div>
                        <button
                          className="icon"
                          title="Close"
                          onClick={() => setTweakOpen(false)}
                        >
                          <X size={15} />
                        </button>
                      </div>
                      <small>
                        Feeds this evaluation's weaknesses, suggestions, and
                        metrics back into the LLM for 1–3 minimal, targeted
                        edits (guardrail bullets, takeover/tier tweaks, or exact
                        bio phrase swaps) without rewriting what already scored
                        well.
                      </small>
                      {(tweakRounds[a.character] || 0) >= 2 && (
                        <small className="gold">
                          Heads-up: {a.character} has already been polished{" "}
                          {tweakRounds[a.character]} times this session — extra
                          rounds risk chasing LLM-judge noise.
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
                            (c: Change & { reason?: string }) => (
                              <div className="panel stack" key={c.path}>
                                <label>
                                  <input
                                    type="checkbox"
                                    checked={tweakSelected.includes(c.path)}
                                    onChange={(e) =>
                                      setTweakSelected(
                                        e.target.checked
                                          ? [...tweakSelected, c.path]
                                          : tweakSelected.filter(
                                              (p) => p !== c.path,
                                            ),
                                      )
                                    }
                                  />
                                  <b>{fieldLabel(c.path)}</b>
                                </label>
                                {c.reason && (
                                  <small className="gold">{c.reason}</small>
                                )}
                                <div className="grid diff">
                                  <div>
                                    <small>Before</small>
                                    <pre>{displayVal(c.before)}</pre>
                                  </div>
                                  <div>
                                    <small>After</small>
                                    <pre>{displayVal(c.after)}</pre>
                                  </div>
                                </div>
                              </div>
                            ),
                          )}
                          <div className="row wrap">
                            <button
                              className="primary"
                              disabled={
                                tweakBusy || busy || !tweakSelected.length
                              }
                              onClick={() => applyTweaks(true)}
                            >
                              <Check size={14} />
                              Apply selected &amp; re-grade
                            </button>
                            <button
                              disabled={
                                tweakBusy || busy || !tweakSelected.length
                              }
                              onClick={() => applyTweaks(false)}
                            >
                              Apply only
                            </button>
                          </div>
                        </div>
                      )}
                    </section>
                  )}
                  {keys.map((k) => (
                    <div
                      className="stack baritem"
                      key={k}
                      title={`${RUBRIC[k].source} (${RUBRIC[k].weight}): ${RUBRIC[k].summary}`}
                    >
                      <div className="bar">
                        <span>
                          {title(k)} <small>({RUBRIC[k].weight})</small>
                        </span>
                        <progress max={10} value={a.scores[k]} />
                        <b>{a.scores[k]}</b>
                        {b && (
                          <span>Δ {(a.scores[k] - b.scores[k]).toFixed(2)}</span>
                        )}
                      </div>
                      <small className="muted">
                        {RUBRIC[k].source} — {RUBRIC[k].summary}
                      </small>
                    </div>
                  ))}
                  {["strengths", "weaknesses", "suggestions"].map((k) => (
                    <div key={k}>
                      <b>{title(k)}</b> · {a[k].join(" ")}
                    </div>
                  ))}
                  <small>
                    Quantitative static craft score:{" "}
                    <b className="gold">{a.metrics.score}/10</b> · Opening
                    diversity {Math.round(a.metrics.opening_diversity * 100)}% ·{" "}
                    {a.metrics.parrots} echoes · {a.metrics.leaks} leaks ·{" "}
                    {a.metrics.in_range}/{a.turns.length} replies in 180–300w
                    range
                  </small>
                </section>
                <select
                  value={second}
                  aria-label="Compare transcript"
                  onChange={(e) => compare(e.target.value)}
                >
                  <option value="">Compare with another run…</option>
                  {reports
                    .filter((r) => r.id !== first)
                    .map((r) => (
                      <option value={r.id} key={r.id}>
                        {r.character} · {new Date(r.created).toLocaleString()}
                      </option>
                    ))}
                </select>
                <div className={b ? "grid" : "stack"}>
                  {[a, b].map(
                    (r) =>
                      r && (
                        <section key={r.id} className="panel stack">
                          <h3>{r.character} · Transcript</h3>
                          {r.greeting}
                          {r.turns.map((t: Row, i: number) => (
                            <div key={i} className="subpanel">
                              <b className="gold">
                                {i + 1} · {t.user}
                              </b>
                              <p>{t.reply}</p>
                              <small>
                                {t.words} words · {t.latency_ms} ms ·{" "}
                                {t.lore.join(", ")}
                              </small>
                            </div>
                          ))}
                        </section>
                      ),
                  )}
                </div>
              </>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
