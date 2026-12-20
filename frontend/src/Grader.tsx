import { useMemo, useState } from "react";
import { Play, SlidersHorizontal, ArrowLeft, Info, Search } from "lucide-react";
import { Context, Row, enc, title, useJob, useLoad } from "./ui";
import { scripts, keys, RUBRIC } from "./Evaluation";
import { groupRuns, Run } from "./graderHistory";
import Leaderboard from "./Leaderboard";
import { RunHistory, UndoRestore } from "./RunHistory";
import "./grader.css";

export default function Grader({ ctx }: { ctx: Context }) {
  const [primaryId, inspect] = useState(ctx.initialRunId || "");
  const [regrade, setRegrade] = useState<{ id: string; baseline: string }>();
  const { busy, start, progress } = useJob();
  const reports = useLoad<Run[]>("grader/runs", ctx.version);
  const histories = useMemo(() => groupRuns(reports ?? []), [reports]);
  const primary = [...histories.values()]
    .flat()
    .find((r) => r.id === primaryId);
  async function run(scenario: Row, baseline?: string) {
    const ids = await start("grader/run", scenario);
    await ctx.refreshRoster();
    setRegrade(baseline ? { id: ids[0], baseline } : undefined);
    inspect(ids[0]);
  }
  return (
    <div className="scroll">
      <main className="page grader">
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
          <div className="row providers">
            <span className="muted">
              {["playtest", "grader"]
                .map(
                  (task) =>
                    title(task) +
                    " · " +
                    ctx.cfg.llm_providers.find(
                      (p: Row) =>
                        p.id === ctx.cfg.routing[task + "_provider_id"],
                    )?.name,
                )
                .join(" / ")}
            </span>
            <details className="rubric">
              <summary>
                <Info size={15} /> How grades are calculated
              </summary>
              <div className="stack">
                <small>
                  Each playtest simulates an in-character conversation (default
                  8 turns), measures deterministic transcript metrics in Python,
                  and then has the configured Grader model evaluate the bio,
                  transcript, and active taste rules on a 0–10 scale per
                  category. <b>Overall (0–100)</b> = (Voice × 0.25 + Pacing ×
                  0.25 + Initiative × 0.20 + Craft × 0.15 + Taste × 0.15) × 10.
                  Treat scores as a grounded relative ranking signal backed by
                  the transcript and written critique below.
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
          </div>
        </div>

        <div className="split">
          <Scenario
            ctx={ctx}
            run={run}
            busy={busy}
            progress={progress}
            inspecting={primary?.character}
          />
          <div className="stack">
            <Leaderboard
              ctx={ctx}
              histories={histories}
              primary={primary}
              inspect={inspect}
              refresh={ctx.refreshRoster}
            />
            {primary && (
              <RunHistory
                key={primary.id}
                baseline={
                  regrade?.id === primary.id ? regrade.baseline : undefined
                }
                ctx={ctx}
                primary={primary}
                histories={histories}
                inspect={inspect}
                busy={busy}
                run={run}
              />
            )}
          </div>
        </div>
      </main>
    </div>
  );
}

function Scenario({
  ctx,
  inspecting,
  run,
  busy,
  progress,
}: {
  ctx: Context;
  inspecting?: string;
  run: (scenario: Row) => Promise<void>;
  busy: boolean;
  progress: React.ReactNode;
}) {
  const [names, pick] = useState(ctx.name ? [ctx.name] : []),
    [greeting, choose] = useState(0),
    [persona, edit] = useState(Object.values(scripts)[0]),
    [turns, length] = useState(8),
    [relationship, setRelationship] = useState("fresh"),
    [publicScene, setPublicScene] = useState(false);

  const [query, search] = useState("");
  const card = useLoad<Row>(
    names.length === 1 ? "characters/" + enc(names[0]) : "",
    ctx.version,
  );
  const people = ctx.people.filter((p) =>
    p.name.toLowerCase().includes(query.toLowerCase().trim()),
  );
  function select(selected: string[]) {
    choose(0);
    pick(selected);
  }
  return (
    <section className="panel stack scenario">
      <h3>
        <SlidersHorizontal /> Scenario
      </h3>
      <div className="stack scenario-body">
        <details open>
          <summary>
            Characters <span className="badge">{names.length} selected</span>
          </summary>
          <div className="row">
            <div className="search">
              <Search />
              <input
                placeholder="Find…"
                aria-label="Find characters"
                value={query}
                onChange={(e) => search(e.target.value)}
              />
            </div>
            <button
              disabled={!ctx.name}
              onClick={() => {
                search("");
                select([ctx.name]);
              }}
            >
              Current
            </button>
            <button onClick={() => select([])}>Clear</button>
          </div>
          <div className="checklist">
            {people.map((p) => (
              <label key={p.name}>
                <input
                  type="checkbox"
                  checked={names.includes(p.name)}
                  onChange={(e) =>
                    select(
                      e.target.checked
                        ? [...names, p.name]
                        : names.filter((n) => n !== p.name),
                    )
                  }
                />
                {p.name}
              </label>
            ))}
            {!people.length && <small>No matches</small>}
          </div>
        </details>
        <div className="row">
          <label>
            Greeting
            <select value={greeting} onChange={(e) => choose(+e.target.value)}>
              <option value={0}>First message</option>
              {card?.data.alternate_greetings.map((_: string, i: number) => (
                <option key={i} value={i + 1}>
                  Alternate {i + 1}
                </option>
              ))}
            </select>
          </label>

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
        </div>
        <label>
          Test persona
          <select onChange={(e) => edit(scripts[e.target.value])}>
            {Object.keys(scripts).map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <textarea
          rows={2}
          aria-label="Persona script"
          value={persona}
          onChange={(e) => edit(e.target.value)}
        />

        <div className="row">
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
        </div>
        {names.length === 1 &&
          names[0] !== inspecting &&
          ctx.people.find((p) => p.name === names[0])?.can_undo_restore && (
            <UndoRestore name={names[0]} refresh={ctx.refreshRoster} />
          )}
      </div>
      <button
        className="primary"
        disabled={
          busy || !names.length || !persona.trim() || turns < 1 || turns > 32
        }
        onClick={() =>
          run({
            characters: names,
            persona,
            turns,
            greeting:
              greeting <= (card?.data.alternate_greetings.length ?? 0)
                ? greeting
                : 0,
            relationship,
            public_scene: publicScene,
          })
        }
      >
        <Play />
        {names.length > 1 ? "Batch grade" : "Run playtest"}
      </button>
      {progress}
    </section>
  );
}
