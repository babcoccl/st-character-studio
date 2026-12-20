import { useEffect, useState } from "react";
import { Bookmark, Check, Image, LoaderCircle, Trash2 } from "lucide-react";
import { BatchItem, rankBatch, status } from "./batchReview";
import { Delta } from "./Evaluation";
import { Inspector } from "./Inspector";
import { api, Context, enc, notify, Row, useLoad } from "./ui";

const stages = [
  "Seeds",
  "Concept",
  "Profiles",
  "Prose",
  "Pass 4",
  "Casting",
  "Lookbook",
  "Grade",
];

function Pipeline({ job }: { job: Row }) {
  const active = stages.indexOf(job.stage?.replace(/ [0-9]+\/[0-9]+$/, ""));
  return (
    <section className="pipeline subpanel">
      <div className="between">
        <b>{job.character || "Character " + (job.position ?? 1)}</b>
        <small className="gold" aria-live="polite">
          Running · {job.position ?? 1}/{job.requested}
        </small>
      </div>
      <ol aria-label="Generation stages">
        {stages.map((stage, i) => {
          const skipped =
            job.skipped?.includes(stage) ||
            (["Casting", "Lookbook"].includes(stage) &&
              job.skipped?.includes("Portrait"));
          const state = skipped
            ? "skipped"
            : i < active
              ? "done"
              : i === active
                ? "active"
                : "";
          return (
            <li
              key={stage}
              className={state}
              aria-current={i === active ? "step" : undefined}
            >
              {state === "done" ? (
                <Check />
              ) : state === "active" ? (
                <LoaderCircle className="spin" />
              ) : (
                <i />
              )}
              {state === "active" ? job.stage : stage}
            </li>
          );
        })}
      </ol>
      <Logs logs={job.logs} live />
    </section>
  );
}

function Logs({ logs, live }: { logs?: string[]; live?: boolean }) {
  if (!logs?.length) return null;
  return (
    <details className="batch-logs">
      <summary>
        {live ? "Live log" : "Run log"} · {logs.length} entries
      </summary>
      <div>
        {logs
          .slice()
          .reverse()
          .map((log, i) => (
            <p key={logs.length - i}>{log}</p>
          ))}
      </div>
    </details>
  );
}

function historyLabel(run: Row) {
  const when = run.started
    ? new Date(run.started).toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
        second: "2-digit",
      })
    : "Earlier batch";
  const average = run.avg_score == null ? "—" : run.avg_score.toFixed(1);
  return `${when} · ${run.kept_count} kept · ${average} avg`;
}

export function Workbench({
  ctx,
  job,
  setup,
}: {
  ctx: Context;
  job?: Row;
  setup: () => void;
}) {
  const history = useLoad<Row[]>("drafter/batches", ctx.version);
  const id = ctx.batch.id || job?.job_id || history?.[0]?.batch_id;
  const current = history?.find((r) => r.batch_id === id);
  const live = job && job.job_id === id;
  const path = current ? "drafter/batches/" + enc(id) : "";
  const run = useLoad<{ items: BatchItem[]; logs?: string[] }>(
    path,
    ctx.version,
  );
  const [filter, setFilter] = useState("");
  const [sort, setSort] = useState("highest");
  const [pending, setPending] = useState("");
  const items = run?.items ?? [];
  const ranked = rankBatch(items, sort, filter);
  const selected =
    ranked.find((i) => i.name === ctx.batch.character && i.exists) ??
    ranked.find((i) => i.exists);
  const character = selected?.name ?? "";
  const { selectBatch } = ctx;

  useEffect(() => {
    if (run && (id !== ctx.batch.id || character !== ctx.batch.character)) {
      selectBatch({ id, character });
    }
  }, [run, id, character, ctx.batch, selectBatch]);

  function switchBatch(next: string) {
    if (!ctx.leave()) return;
    selectBatch({ id: next, character: "" });
    setFilter("");
  }

  function filterCohort(next: string) {
    if (next && selected && status(selected) !== next && !ctx.leave()) return;
    setFilter(next);
  }

  async function update(item: BatchItem, remove = false) {
    if (remove) {
      const warning =
        item.name === character && ctx.isDirty
          ? " Unsaved edits will be discarded."
          : "";
      if (
        !confirm(
          `Delete ${item.name} from the roster? This permanently removes the character JSON and avatar PNG.${warning}`,
        )
      )
        return;
    }
    setPending(item.name);
    try {
      if (remove) {
        await api(
          "characters/" + enc(item.name) + "?batch_id=" + enc(id),
          "DELETE",
        );
        if (item.name === character) ctx.dirty(false);
        notify(`Deleted ${item.name} from the roster`);
      } else {
        if (filter && item.name === character && ctx.isDirty) setFilter("");
        await api(path + "/keep", "PUT", { name: item.name, kept: !item.kept });
      }
      await ctx.refreshRoster();
    } finally {
      setPending("");
    }
  }

  if (!id && history)
    return (
      <section className="panel empty">
        <h2>No batches yet</h2>
        <button className="primary" onClick={setup}>
          Configure a batch
        </button>
      </section>
    );

  return (
    <div className="workbench">
      <section className="cohort panel stack" aria-label="Batch cohort">
        <div className="between">
          <h3>Batch history</h3>
          {current && (
            <small>
              {live
                ? "Running"
                : current.status === "cancelled"
                  ? "Stopped"
                  : current.status === "running"
                    ? "Interrupted"
                    : "Complete"}{" "}
              · {current.saved_count}/{current.requested} saved
            </small>
          )}
        </div>
        <select
          aria-label="Batch history"
          value={id || ""}
          onChange={(e) => switchBatch(e.target.value)}
        >
          {job && !history?.some((r) => r.batch_id === job.job_id) && (
            <option value={job.job_id}>
              Running · {job.requested} characters
            </option>
          )}
          {history?.map((r) => (
            <option key={r.batch_id} value={r.batch_id}>
              {job?.job_id === r.batch_id ? "Live · " : ""}
              {historyLabel(r)}
            </option>
          ))}
        </select>
        {live ? <Pipeline job={job} /> : <Logs logs={run?.logs} />}
        <div className="row cohort-controls">
          <select
            aria-label="Filter cohort"
            value={filter}
            onChange={(e) => filterCohort(e.target.value)}
          >
            <option value="">All statuses</option>
            {["Ready", "Kept", "Failed", "Deleted"].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
          <select
            aria-label="Sort cohort"
            value={sort}
            onChange={(e) => setSort(e.target.value)}
          >
            <option value="highest">Highest score</option>
            <option value="lowest">Lowest score</option>
            <option value="name">Name A–Z</option>
          </select>
        </div>
        <div className="stack cohort-list">
          {ranked.map((item, index) => {
            const person = ctx.people.find((p) => p.name === item.name);
            const label = status(item);
            const focused = selected === item;
            return (
              <article
                key={item.name + (item.exists ? "" : index)}
                className={
                  "batchrow " +
                  label.toLowerCase() +
                  (focused ? " focused" : "")
                }
              >
                <button
                  className="select-card"
                  aria-label={"Inspect " + item.name}
                  aria-pressed={focused}
                  disabled={!item.exists}
                  onClick={() => {
                    if (!focused && ctx.leave())
                      selectBatch({ id, character: item.name });
                  }}
                >
                  {item.exists && person?.avatar ? (
                    <img
                      className="batchthumb"
                      alt=""
                      src={`/api/characters/${enc(item.name)}/avatar?thumb=true&v=${ctx.version}`}
                    />
                  ) : (
                    <span className="batchthumb">
                      <Image />
                    </span>
                  )}
                  <span className="batchinfo stack">
                    <strong>{item.name}</strong>
                    {item.archetype && <small>{item.archetype}</small>}
                    {item.exists && (
                      <small>
                        {item.face_count ?? 0} faces ·{" "}
                        {item.outfit_preview_count ?? 0} looks
                      </small>
                    )}
                    {item.exists && (
                      <span className="row wrap">
                        <b className="gold">
                          {item.latest_overall ?? "Ungraded"}
                        </b>
                        {item.initial_overall != null &&
                          item.latest_overall != null &&
                          item.latest_run_id &&
                          item.latest_run_id !== item.initial_run_id && (
                            <Delta
                              current={item.latest_overall}
                              original={item.initial_overall}
                            />
                          )}
                      </span>
                    )}
                    <span className="row wrap">
                      <small className="badge">{label}</small>
                      {item.exists && (
                        <small>Round {person?.tweak_rounds ?? 0}/2</small>
                      )}
                    </span>
                  </span>
                </button>
                {item.exists && (
                  <div className="stack card-actions">
                    <button
                      aria-label={"Keep " + item.name}
                      title={item.kept ? "Remove from kept" : "Keep"}
                      aria-pressed={item.kept}
                      className={"icon " + (item.kept ? "gold" : "")}
                      disabled={!!pending}
                      onClick={() => update(item)}
                    >
                      <Bookmark fill={item.kept ? "currentColor" : "none"} />
                    </button>
                    <button
                      className="icon danger"
                      aria-label={"Delete " + item.name}
                      title="Delete character"
                      disabled={!!pending}
                      onClick={() => update(item, true)}
                    >
                      <Trash2 />
                    </button>
                  </div>
                )}
                {item.error &&
                  (label === "Failed" || item.status === "completed") && (
                    <small className="error">{item.error}</small>
                  )}
              </article>
            );
          })}
          {!ranked.length && run && !live && (
            <small>No characters match this view.</small>
          )}
        </div>
      </section>
      {selected ? (
        <Inspector
          key={id + ":" + selected.name}
          ctx={ctx}
          item={selected}
          pending={!!pending}
          remove={() => update(selected, true)}
        />
      ) : (
        <section className="panel empty waiting">
          {live ? (
            <>
              <LoaderCircle className="spin" />
              <h2>{job.stage || "Starting batch"}</h2>
              <p>{job.logs.at(-1)}</p>
              <small>Review each character as soon as it’s saved.</small>
            </>
          ) : (
            <p>
              {run ? "Select a saved character to review." : "Loading batch…"}
            </p>
          )}
        </section>
      )}
    </div>
  );
}
