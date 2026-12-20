import { useState } from "react";
import {
  Play,
  Trophy,
  SlidersHorizontal,
  ArrowDownUp,
  ChartColumn,
  ArrowLeft,
  Info,
} from "lucide-react";
import { Context, Row, enc, title, useJob, useLoad } from "./ui";
import { RelationshipSummary } from "./Relationship";
import {
  scripts,
  keys,
  RUBRIC,
  Delta,
  ScoreBars,
  Feedback,
  Transcript,
  EvaluationActions,
} from "./Evaluation";
export default function Grader({ ctx }: { ctx: Context }) {
  const [names, pick] = useState(ctx.name ? [ctx.name] : []),
    [greeting, choose] = useState(0),
    [persona, edit] = useState(Object.values(scripts)[0]),
    [turns, length] = useState(8),
    [relationship, setRelationship] = useState("fresh"),
    [publicScene, setPublicScene] = useState(false);
  const [first, select] = useState(ctx.initialRunId || ""),
    [second, compare] = useState(""),
    [sort, order] = useState("overall"),
    [desc, reverse] = useState(true);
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
      scenario || {
        characters: names,
        persona,
        turns,
        greeting,
        relationship,
        public_scene: publicScene,
      },
    );
    await ctx.refreshRoster();
    compare(scenario ? first : "");
    select(ids[0]);
  }
  return (
    <div className="scroll">
      <main className="page">
        <div className="between">
          <div className="row wrap">
            {ctx.returnToBatch && (
              <button className="chosen" onClick={ctx.backToBatch}>
                <ArrowLeft />
                Back to Batch Workbench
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
            <Info size={15} /> How grades are calculated (weights, code metrics
            &amp; rubric)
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
            <dl className="stack">
              {keys.map((k) => (
                <div key={k}>
                  <dt className="row wrap">
                    <b>{title(k)}</b>
                    <span className="gold">{RUBRIC[k].weight}</span>
                    <span className="badge">{RUBRIC[k].source}</span>
                  </dt>
                  <dd>{RUBRIC[k].summary}</dd>
                </div>
              ))}
            </dl>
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
            <label>
              Relationship
              <select
                value={relationship}
                onChange={(e) => setRelationship(e.target.value)}
              >
                <option value="fresh">Fresh start</option>
                <option value="continue">Continue relationship</option>
                <option value="off">Off</option>
              </select>
            </label>
            {relationship !== "off" && (
              <label>
                <input
                  type="checkbox"
                  checked={publicScene}
                  onChange={(e) => setPublicScene(e.target.checked)}
                />
                Public scene
              </label>
            )}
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
                      {b && <Delta current={a.overall} original={b.overall} />}
                    </h3>
                  </div>
                  <EvaluationActions
                    key={a.id}
                    ctx={ctx}
                    report={a}
                    busy={busy}
                    compare
                    regrade={() =>
                      run({
                        ...a.scenario,
                        characters: [a.character],
                        replay_of: a.scenario.replay_of ?? a.id,
                      })
                    }
                  />
                  <ScoreBars report={a} baseline={b?.scores} />
                  <Feedback report={a} />
                  {a.relationship && (
                    <RelationshipSummary
                      heading="Relationship outcome"
                      summary={a.relationship.summary}
                      actions={a.relationship.unlocked}
                      details={a.relationship}
                    />
                  )}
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
                          <Transcript report={r} />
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
