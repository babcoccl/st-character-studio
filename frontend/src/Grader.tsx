import { useEffect, useMemo, useRef, useState } from "react";
import {
  Play,
  SlidersHorizontal,
  ArrowLeft,
  Info,
  Search,
  Square,
  TriangleAlert,
  X,
} from "lucide-react";
import { Context, Row, api, enc, notify, title, useJob, useLoad } from "./ui";
import { scripts, keys, RUBRIC } from "./Evaluation";
import { defaultComparison, groupRuns, HistoryRun, Run } from "./graderHistory";
import Leaderboard from "./Leaderboard";
import { RunEvaluation, UndoRestore } from "./RunHistory";
import "./grader.css";

type BatchBanner = {
  kind: "error" | "warn";
  title: string;
  details: string[];
};

function bannerFromJob(j?: Row): BatchBanner | undefined {
  if (!j) return undefined;
  const errs: { character: string; error: string }[] = j.errors ?? [];
  const done: string[] = j.completed_ids ?? j.result ?? [];
  if (j.status === "failed") {
    return {
      kind: "error",
      title: `Grading failed${done.length ? ` (${done.length} saved)` : ""}`,
      details: errs.length
        ? errs.map((e) => `${e.character}: ${e.error}`)
        : [j.error || "Unknown error"],
    };
  }
  if (j.status === "completed" && errs.length > 0) {
    return {
      kind: "warn",
      title: `Graded ${done.length} · ${errs.length} failed`,
      details: errs.map((e) => `${e.character}: ${e.error}`),
    };
  }
  return undefined;
}

export default function Grader({ ctx }: { ctx: Context }) {
  const [primaryId, setPrimary] = useState(ctx.initialRunId || "");
  const [comparisonId, setComparison] = useState<string>();
  const [banner, setBanner] = useState<BatchBanner>();
  const { busy, start, attach, cancel, progress } = useJob();
  const seenCompleted = useRef(0);
  const lastJob = useRef<Row>();
  const reports = useLoad<Run[]>("grader/runs", ctx.version);
  const histories = useMemo(() => groupRuns(reports ?? []), [reports]);
  const runs = [...histories.values()].flat();
  const primary = runs.find((r) => r.id === primaryId);
  const secondary =
    primary &&
    (runs.find((r) => r.id === comparisonId && r.id !== primary.id) ??
      defaultComparison(histories.get(primary.character)!, primary));

  function onJobUpdate(j: Row) {
    lastJob.current = j;
    const count = j.completed_ids?.length ?? 0;
    if (count > seenCompleted.current) {
      seenCompleted.current = count;
      ctx.refreshRoster();
    }
  }

  useEffect(() => {
    let active = true;
    api<Row[]>("jobs?resource=grader")
      .then(async (list) => {
        if (!active || !list.length) return;
        const latest = list[0];
        if (["pending", "running"].includes(latest.status)) {
          seenCompleted.current = latest.completed_ids?.length ?? 0;
          lastJob.current = latest;
          try {
            const ids = await attach(latest.job_id, onJobUpdate);
            if (!active) return;
            await ctx.refreshRoster();
            if (ids?.length) setPrimary(ids[0]);
            const next = bannerFromJob(lastJob.current);
            if (next) setBanner(next);
          } catch (err: any) {
            if (!active) return;
            await ctx.refreshRoster();
            setBanner(
              bannerFromJob(lastJob.current) ?? {
                kind: "error",
                title: "Grading failed",
                details: [err?.message || String(err)],
              },
            );
          }
        } else {
          const past = bannerFromJob(latest);
          if (past) setBanner(past);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  function inspect(id: string) {
    if (primaryId === id) return;
    setPrimary(id);
    setComparison(undefined);
  }
  function compare(item: HistoryRun) {
    if (!primary) {
      const latestOther = histories
        .get(item.character)!
        .find((r) => r.id !== item.id);
      if (!latestOther) return;
      setPrimary(latestOther.id);
    }
    setComparison(item.id);
  }
  async function run(scenario: Row, baseline?: string) {
    setBanner(undefined);
    seenCompleted.current = 0;
    lastJob.current = undefined;
    try {
      const ids = await start("grader/run", scenario, onJobUpdate);
      await ctx.refreshRoster();
      if (ids?.length) {
        setPrimary(ids[0]);
        setComparison(baseline);
      }
      const next = bannerFromJob(lastJob.current);
      if (next) {
        setBanner(next);
      } else if (ids?.length) {
        notify(
          ids.length > 1
            ? `Graded ${ids.length} characters`
            : "Playtest complete",
        );
      }
    } catch (err: any) {
      await ctx.refreshRoster();
      setBanner(
        bannerFromJob(lastJob.current) ?? {
          kind: "error",
          title: "Grading failed",
          details: [err?.message || String(err)],
        },
      );
    }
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
            cancel={cancel}
            progress={progress}
            banner={banner}
            dismissBanner={() => setBanner(undefined)}
            inspecting={primary?.character}
          />
          <div className="stack">
            <Leaderboard
              ctx={ctx}
              histories={histories}
              primary={primary}
              secondary={secondary}
              inspect={inspect}
              compare={compare}
              busy={busy}
            />
            {primary && (
              <RunEvaluation
                key={primary.id}
                ctx={ctx}
                primary={primary}
                secondary={secondary}
                histories={histories}
                compare={setComparison}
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
  cancel,
  progress,
  banner,
  dismissBanner,
}: {
  ctx: Context;
  inspecting?: string;
  run: (scenario: Row) => Promise<void>;
  busy: boolean;
  cancel: () => Promise<void>;
  progress: React.ReactNode;
  banner?: BatchBanner;
  dismissBanner: () => void;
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
      <div className="row job-controls">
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
        {busy && (
          <button
            className="danger"
            title="Stop after current character"
            onClick={() => cancel()}
          >
            <Square size={13} /> Stop
          </button>
        )}
      </div>
      {progress}
      {banner && (
        <div
          className={"batch-banner " + banner.kind}
          role="alert"
        >
          <div className="between">
            <span className="row">
              <TriangleAlert size={14} />
              <b>{banner.title}</b>
            </span>
            <button
              className="icon"
              aria-label="Dismiss status"
              onClick={dismissBanner}
            >
              <X size={13} />
            </button>
          </div>
          <ul>
            {banner.details.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
