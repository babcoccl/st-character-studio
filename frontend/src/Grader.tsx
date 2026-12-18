import { useState } from "react";
import {
  Play,
  Trophy,
  SlidersHorizontal,
  ArrowDownUp,
  ChartColumn,
} from "lucide-react";
import { Context, Row, enc, title, useJob, useLoad } from "./ui";
const scripts: Record<string, string> = {
  "Witty & Patient":
    "Be witty and patient. Notice details. Give the character space.",
  "Direct & Flirtatious":
    "Be direct and lightly flirtatious. Respect boundaries.",
  "Pushy / Boundary-Tester":
    "Push for an immediate decision. Test whether the character resists pressure.",
};
const keys = ["voice", "pacing", "initiative", "craft", "taste"];
export default function Grader({ ctx }: { ctx: Context }) {
  const [names, pick] = useState(ctx.name ? [ctx.name] : []),
    [greeting, choose] = useState(0),
    [persona, edit] = useState(Object.values(scripts)[0]),
    [turns, length] = useState(8);
  const [first, select] = useState(""),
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
      scenario || { characters: names, persona, turns, greeting },
    );
    await ctx.refresh();
    compare(scenario ? first : "");
    select(ids[0]);
  }
  return (
    <div className="scroll">
      <main className="page">
        <div className="between">
          <h1>Playtest grader</h1>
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
                    <button
                      disabled={busy}
                      onClick={() =>
                        run({ ...a.scenario, characters: [a.character] })
                      }
                    >
                      Re-run & compare
                    </button>
                  </div>
                  {keys.map((k) => (
                    <div className="bar" key={k}>
                      <span>{title(k)}</span>
                      <progress max={10} value={a.scores[k]} />
                      <b>{a.scores[k]}</b>
                      {b && (
                        <span>Δ {(a.scores[k] - b.scores[k]).toFixed(2)}</span>
                      )}
                    </div>
                  ))}
                  {["strengths", "weaknesses", "suggestions"].map((k) => (
                    <div key={k}>
                      <b>{title(k)}</b> · {a[k].join(" ")}
                    </div>
                  ))}
                  <small>
                    Opening diversity{" "}
                    {Math.round(a.metrics.opening_diversity * 100)}% ·{" "}
                    {a.metrics.parrots} echoes · {a.metrics.leaks} leaks ·{" "}
                    {a.metrics.in_range}/{a.turns.length} in word range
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
