import { ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { History, Trash2, X } from "lucide-react";
import { api, enc, notify, Row } from "./ui";
import { display } from "./Refine";
import type { HistoryRun } from "./graderHistory";

function Dialog({
  heading,
  busy,
  close,
  children,
  wide,
}: {
  heading: string;
  busy: boolean;
  close: () => void;
  children: ReactNode;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog
      className={"panel grader-dialog" + (wide ? " review-card" : "")}
      ref={ref}
      aria-label={heading}
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
    >
      <div className="between">
        <h2>{heading}</h2>
        <button
          className="icon"
          aria-label="Close"
          disabled={busy}
          onClick={close}
        >
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}

type DialogActions = { close: () => void; refresh: () => Promise<void> };

function runCount(count: number) {
  return `${count} ${count === 1 ? "run" : "runs"}`;
}

export function CleanupDialog({
  selected,
  characters,
  close,
  refresh,
}: DialogActions & {
  selected: string[];
  characters: string[];
}) {
  const [mode, setMode] = useState(selected.length ? "selected" : "orphaned"),
    [keep, setKeep] = useState("2"),
    [preserve, setPreserve] = useState(true),
    [character, setCharacter] = useState(""),
    [busy, setBusy] = useState(false),
    [preview, setPreview] = useState<Row>(),
    [error, setError] = useState("");
  const body = useMemo(
    () =>
      mode === "keep_latest"
        ? {
            mode,
            keep_per_character: Number(keep),
            preserve_best: preserve,
            character: character || undefined,
          }
        : mode === "selected"
          ? { mode, run_ids: selected }
          : { mode },
    [mode, keep, preserve, character, selected],
  );
  const valid =
    mode !== "keep_latest" ||
    (Number.isInteger(+keep) && +keep >= 1 && +keep <= 20);
  const result = preview?.body === body ? preview : undefined;
  useEffect(() => {
    let active = true;
    setError("");
    if (valid)
      api("grader/runs/cleanup", "POST", { ...body, dry_run: true })
        .then((data) => {
          if (active) setPreview({ ...data, body });
        })
        .catch((err) => {
          if (active) setError(err.message);
        });
    return () => {
      active = false;
    };
  }, [body, valid]);
  async function remove() {
    if (!result) return;
    setBusy(true);
    try {
      const data = await api("grader/runs/cleanup", "POST", {
        ...body,
        expected_ids: result.deleted_ids,
      });
      notify(
        `Deleted ${runCount(data.deleted_count)} · Kept ${data.kept_count}`,
      );
      close();
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog heading="Clean up runs" busy={busy} close={close}>
      <fieldset className="stack" disabled={busy}>
        <label>
          Cleanup method
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="orphaned">
              Remove orphaned runs (deleted characters)
            </option>
            <option value="keep_latest">
              Keep latest N runs per character
            </option>
            {!!selected.length && (
              <option value="selected">
                Delete selected runs ({selected.length})
              </option>
            )}
          </select>
        </label>
        {mode === "keep_latest" && (
          <>
            <div className="grid">
              <label>
                Keep latest
                <input
                  type="number"
                  min="1"
                  max="20"
                  value={keep}
                  onChange={(e) => setKeep(e.target.value)}
                />
              </label>
              <label>
                Character
                <select
                  value={character}
                  onChange={(e) => setCharacter(e.target.value)}
                >
                  <option value="">All characters</option>
                  {characters.map((name) => (
                    <option key={name}>{name}</option>
                  ))}
                </select>
              </label>
            </div>
            <label>
              <input
                type="checkbox"
                checked={preserve}
                onChange={(e) => setPreserve(e.target.checked)}
              />
              Always keep each character’s highest-scoring run
            </label>
          </>
        )}
      </fieldset>
      <div className="subpanel stack" aria-live="polite">
        <strong className="gold">
          {error ||
            (!valid
              ? "Choose a number from 1 to 20."
              : result
                ? `Will delete ${runCount(result.deleted_count)}, keeping ${result.kept_count}`
                : "Calculating…")}
        </strong>
        <small>
          Deletion permanently removes the reports and their snapshots.
          Character cards and portraits stay in place.
        </small>
      </div>
      <div className="row dialog-actions">
        <button disabled={busy} onClick={close}>
          Cancel
        </button>
        <button
          className="delete-runs"
          disabled={busy || !!error || !valid || !result?.deleted_count}
          onClick={remove}
        >
          <Trash2 /> Delete {runCount(result?.deleted_count ?? 0)}
        </button>
      </div>
    </Dialog>
  );
}

export function CardChanges({
  data,
  left,
  right,
}: {
  data: Row;
  left: string;
  right: string;
}) {
  if (data.identical) return <small>Card fields are identical.</small>;
  return (
    <div className="stack">
      {data.changes.map((change: Row) => (
        <div key={change.path}>
          <b title={change.path}>{change.label}</b>
          <div className="grid diff">
            <div>
              <small>{left}</small>
              <pre>{display(change.before)}</pre>
            </div>
            <div>
              <small>{right}</small>
              <pre>{display(change.after)}</pre>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

export function RestoreDialog({
  run,
  close,
  refresh,
}: DialogActions & { run: HistoryRun }) {
  const path = "grader/runs/" + enc(run.id);
  const [diff, setDiff] = useState<Row>(),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api(path + "/card-diff")
      .then((data) => {
        if (active) setDiff(data);
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [path]);
  async function restore() {
    if (!diff) return;
    setBusy(true);
    try {
      await api(path + "/restore?revision=" + enc(diff.revision), "POST");
      notify(`${run.character} restored to Run #${run.number}.`);
      close();
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog heading="Diff & Restore" close={close} busy={busy} wide>
      <div>
        <h3>
          {run.character} · Run #{run.number}{" "}
          <span className="gold">{run.overall}/100</span>
        </h3>
        <small>
          {new Date(run.created).toLocaleString()}
          {diff &&
            ` · ${diff.changes.length} changed ${diff.changes.length === 1 ? "field" : "fields"}`}
        </small>
      </div>
      <div className="change-list">
        {diff ? (
          <CardChanges
            data={diff}
            left="Current card"
            right={"Run #" + run.number + " snapshot"}
          />
        ) : error ? null : (
          "Loading…"
        )}
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : (
        <small>
          Restore keeps the current portrait and saves the current card for
          one-step undo.
        </small>
      )}
      <div className="row dialog-actions">
        <button disabled={busy} onClick={close}>
          Cancel
        </button>
        <button
          className="primary"
          disabled={busy || !diff || diff.identical || !!error}
          onClick={restore}
        >
          <History /> Restore card to this run
        </button>
      </div>
    </Dialog>
  );
}
