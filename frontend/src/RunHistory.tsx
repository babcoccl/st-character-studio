import { useState } from "react";
import { ChartColumn, Undo2 } from "lucide-react";
import { Context, Row, api, enc, notify, useLoad } from "./ui";
import { RelationshipSummary } from "./Relationship";
import {
  Delta,
  ScoreBars,
  Feedback,
  Transcript,
  TranscriptTurn,
  EvaluationActions,
} from "./Evaluation";
import { HistoryRun, runDate } from "./graderHistory";
import { CardChanges } from "./GraderDialogs";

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

export function RunEvaluation({
  ctx,
  primary,
  secondary,
  histories,
  compare,
  run,
  busy,
}: {
  ctx: Context;
  primary: HistoryRun;
  secondary?: HistoryRun;
  histories: Map<string, HistoryRun[]>;
  compare: (id?: string) => void;
  run: (scenario: Row, baseline: string) => Promise<void>;
  busy: boolean;
}) {
  const history = histories.get(primary.character)!;
  const others = [...histories.values()]
    .flat()
    .filter(
      (r) =>
        r.character !== primary.character &&
        (r.exists || r.id === secondary?.id),
    );
  const cross = !!secondary && secondary.character !== primary.character;
  const base = "grader/runs/" + enc(primary.id);
  const a = useLoad<Row>(base);
  const b = useLoad<Row>(secondary ? "grader/runs/" + enc(secondary.id) : "");
  const diff = useLoad<Row>(
    primary.has_snapshot && secondary?.has_snapshot
      ? base + "/card-diff?against=" + enc(secondary.id)
      : "",
  );
  const person = ctx.people.find((p) => p.name === primary.character);
  return (
    <>
      {a && (
        <section className="panel stack evaluation">
          {(others.length > 0 || person?.can_undo_restore) && (
            <div className="between wrap">
              {!!others.length && (
                <div className="row wrap">
                  <label>
                    <input
                      type="checkbox"
                      checked={cross}
                      onChange={(e) => {
                        compare(e.target.checked ? others[0].id : undefined);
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
              {person?.can_undo_restore && (
                <UndoRestore
                  name={primary.character}
                  refresh={ctx.refreshRoster}
                />
              )}
            </div>
          )}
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
        (b && secondary ? (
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
