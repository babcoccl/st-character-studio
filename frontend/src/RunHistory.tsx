import { useEffect, useRef, useState } from "react";
import { ChartColumn, History, Trash2, Undo2 } from "lucide-react";
import { Context, Row, api, enc, notify, title, useLoad } from "./ui";
import { RelationshipSummary } from "./Relationship";
import {
  scripts,
  Trend,
  Delta,
  ScoreBars,
  Feedback,
  Transcript,
  TranscriptTurn,
  EvaluationActions,
} from "./Evaluation";
import { HistoryRun, defaultComparison } from "./graderHistory";
import { CardChanges, RestoreDialog } from "./GraderDialogs";
import { runDate } from "./Leaderboard";

function scenario(run: HistoryRun) {
  const preset = Object.keys(scripts).find(
    (key) => scripts[key] === run.persona,
  );
  const persona = preset || run.persona || "Custom";
  return [
    run.turns_count + " turns",
    title(run.relationship_mode),
    persona,
  ].join(" · ");
}

export function UndoRestore({
  name,
  refresh,
}: {
  name: string;
  refresh: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  async function undo() {
    setBusy(true);
    try {
      await api("characters/" + enc(name) + "/undo-restore", "POST");
      notify(name + " restored to the pre-restore card.");
      await refresh();
    } finally {
      setBusy(false);
    }
  }
  return (
    <button disabled={busy} onClick={undo}>
      <Undo2 />
      Undo restore
    </button>
  );
}

export function RunHistory({
  ctx,
  primary,
  baseline,
  histories,
  inspect,
  run,
  busy,
}: {
  ctx: Context;
  primary: HistoryRun;
  baseline?: string;
  histories: Map<string, HistoryRun[]>;
  inspect: (id: string) => void;
  run: (scenario: Row, baseline: string) => Promise<void>;
  busy: boolean;
}) {
  const [comparison, compare] = useState(baseline),
    [cross, setCross] = useState(false),
    [restore, setRestore] = useState<HistoryRun>();
  const history = histories.get(primary.character)!;
  const others = [...histories.values()]
    .flat()
    .filter((r) => r.character !== primary.character && r.exists);
  const candidates = cross
    ? others
    : history.filter((r) => r.id !== primary.id);
  const secondary =
    candidates.find((r) => r.id === comparison) ??
    (cross ? others[0] : defaultComparison(history, primary));
  const base = "grader/runs/" + enc(primary.id);
  const a = useLoad<Row>(base);
  const b = useLoad<Row>(secondary ? "grader/runs/" + enc(secondary.id) : "");
  const diff = useLoad<Row>(
    primary.has_snapshot && secondary?.has_snapshot
      ? base + "/card-diff?against=" + enc(secondary.id)
      : "",
  );
  const panel = useRef<HTMLElement>(null);
  const selected = useRef<HTMLDivElement>(null);
  const person = ctx.people.find((p) => p.name === primary.character);
  useEffect(() => {
    selected.current?.scrollIntoView({ block: "nearest" });
    panel.current?.scrollIntoView({ block: "nearest" });
  }, []);
  async function remove(item: HistoryRun) {
    if (
      !confirm(
        `Delete ${item.character} Run #${item.number} from ${runDate(item.created)} and its snapshot? This is permanent.`,
      )
    )
      return;
    await api("grader/runs/" + enc(item.id), "DELETE");
    if (item.id === primary.id) inspect("");
    await ctx.refreshRoster();
    notify("Run deleted");
  }
  return (
    <>
      <section className="panel stack run-history" ref={panel}>
        <div className="between wrap">
          <h3>
            <History /> {primary.character} · Run history{" "}
            <span className="badge">{history.length}</span>
          </h3>
          {person?.can_undo_restore && (
            <UndoRestore name={primary.character} refresh={ctx.refreshRoster} />
          )}
        </div>
        <div className="timeline">
          {history.map((item) => {
            const active = primary.id === item.id,
              baseline = secondary?.id === item.id;
            const reason = !item.has_snapshot
              ? "Snapshot not captured for legacy run"
              : !item.exists
                ? "Character deleted"
                : undefined;
            return (
              <div
                key={item.id}
                ref={active ? selected : null}
                className={
                  "between timeline-row" +
                  (active ? " primary-run" : baseline ? " baseline-run" : "")
                }
              >
                <div className="run-meta">
                  <div className="row wrap">
                    <b>Run #{item.number}</b>
                    <strong className="gold">{item.overall.toFixed(1)}</strong>
                    {item.trend != null && <Trend change={item.trend} />}
                    {item.has_snapshot && (
                      <span className="badge">Snapshot</span>
                    )}
                  </div>
                  <small title={scenario(item)}>
                    {runDate(item.created)} · {scenario(item)}
                  </small>
                </div>
                <div className="row">
                  <button
                    className={active ? "chosen" : ""}
                    aria-pressed={active}
                    onClick={() => inspect(item.id)}
                  >
                    Inspect{active ? " · A" : ""}
                  </button>
                  <button
                    className={baseline ? "chosen" : ""}
                    aria-pressed={baseline}
                    disabled={active}
                    onClick={() => {
                      setCross(false);
                      compare(item.id);
                    }}
                  >
                    Compare{baseline ? " · B" : ""}
                  </button>
                  <button
                    title={reason}
                    disabled={!!reason || busy}
                    onClick={() => setRestore(item)}
                  >
                    Diff &amp; Restore
                  </button>
                  <button
                    className="icon"
                    title="Delete"
                    aria-label={"Delete run " + item.number}
                    disabled={busy}
                    onClick={() => remove(item)}
                  >
                    <Trash2 />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
        {!!others.length && (
          <div className="row wrap">
            <label>
              <input
                type="checkbox"
                checked={cross}
                onChange={(e) => {
                  setCross(e.target.checked);
                  compare(undefined);
                }}
              />
              Compare against another character
            </label>
            {cross && (
              <select
                aria-label="Comparison run"
                value={secondary?.id}
                onChange={(e) => compare(e.target.value)}
              >
                {others.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.character} · Run #{r.number} · {r.overall} ·{" "}
                    {runDate(r.created)}
                  </option>
                ))}
              </select>
            )}
          </div>
        )}
      </section>
      {restore && (
        <RestoreDialog
          key={restore.id}
          run={restore}
          close={() => setRestore(undefined)}
          refresh={ctx.refreshRoster}
        />
      )}
      {a && (
        <section className="panel stack evaluation">
          <div className={b ? "grid" : "stack"}>
            <div className="stack">
              <h3>
                <ChartColumn /> A · {a.character} #{primary.number} ·{" "}
                {a.overall}/100{" "}
                {b && <Delta current={a.overall} original={b.overall} />}
              </h3>
              <ScoreBars report={a} baseline={b?.scores} compact={!!b} />
            </div>
            {b && (
              <div className="stack">
                <h3>
                  B · {b.character} #{secondary?.number} · {b.overall}/100
                </h3>
                <ScoreBars report={b} compact />
              </div>
            )}
          </div>
          {b && (
            <details className="subpanel" open>
              <summary>
                Card differences {diff && " · " + diff.changes.length}
              </summary>
              {diff ? (
                <CardChanges
                  data={diff}
                  left={"A · " + a.character + " #" + primary.number}
                  right={"B · " + b.character + " #" + secondary?.number}
                />
              ) : (
                <small>
                  {a.has_snapshot && b.has_snapshot
                    ? "Loading…"
                    : "Snapshot not captured for legacy run"}
                </small>
              )}
            </details>
          )}
          <Feedback report={a} />
          <EvaluationActions
            ctx={ctx}
            report={a}
            busy={busy}
            compare
            regrade={() =>
              run(
                {
                  ...a.scenario,
                  characters: [a.character],
                  replay_of: history.some((r) => r.id === a.scenario.replay_of)
                    ? a.scenario.replay_of
                    : a.id,
                },
                a.id,
              )
            }
          />
          {a.relationship && (
            <RelationshipSummary
              heading="Relationship outcome"
              summary={a.relationship.summary}
              actions={a.relationship.unlocked}
              details={a.relationship}
            />
          )}
        </section>
      )}
      {a &&
        (b ? (
          <TranscriptComparison
            a={a}
            b={b}
            primary={primary}
            secondary={secondary}
          />
        ) : (
          <section className="panel stack">
            <h3>{a.character} · Transcript</h3>
            <Transcript report={a} />
          </section>
        ))}
    </>
  );
}

function TranscriptComparison({
  a,
  b,
  primary,
  secondary,
}: {
  a: Row;
  b: Row;
  primary: HistoryRun;
  secondary: HistoryRun;
}) {
  return (
    <section className="panel stack transcript-pair">
      <div className="grid">
        <h3>
          {a.character} · Transcript A · #{primary.number}
        </h3>
        <h3>
          {b.character} · Transcript B · #{secondary.number}
        </h3>
      </div>
      <div
        className={"grid" + (a.greeting !== b.greeting ? " changed-turn" : "")}
      >
        <p>{a.greeting}</p>
        <p>{b.greeting}</p>
      </div>
      {Array.from(
        { length: Math.max(a.turns.length, b.turns.length) },
        (_, i) => {
          const left = a.turns[i],
            right = b.turns[i];
          const changed =
            left?.user !== right?.user || left?.reply !== right?.reply;
          return (
            <div key={i} className={"grid" + (changed ? " changed-turn" : "")}>
              {[left, right].map((turn, j) =>
                turn ? (
                  <TranscriptTurn key={j} turn={turn} index={i} />
                ) : (
                  <small key={j}>No corresponding turn</small>
                ),
              )}
            </div>
          );
        },
      )}
    </section>
  );
}
