import { Fragment, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  ChevronRight,
  ListFilter,
  Search,
  Trash2,
  Trophy,
  UserRound,
} from "lucide-react";
import { Context, api, enc, notify, title } from "./ui";
import { keys, scripts, Trend } from "./Evaluation";
import { HistoryRun, SortKey, runDate, sortRuns } from "./graderHistory";
import { CleanupDialog, RestoreDialog } from "./GraderDialogs";
import { UndoRestore } from "./RunHistory";

function Scores({ run, summary }: { run: HistoryRun; summary?: boolean }) {
  return (
    <>
      <td colSpan={summary ? 1 : 2}>
        <div className="row">
          <b className="gold">{run.overall.toFixed(1)}</b>
          {run.trend != null && <Trend change={run.trend} />}
        </div>
      </td>
      {summary && <td>{run.best.toFixed(1)}</td>}
      {keys.map((k) => (
        <td key={k}>{run.scores[k].toFixed(1)}</td>
      ))}
    </>
  );
}

export default function Leaderboard({
  ctx,
  histories,
  primary,
  secondary,
  inspect,
  compare,
  busy,
}: {
  ctx: Context;
  histories: Map<string, HistoryRun[]>;
  primary?: HistoryRun;
  secondary?: HistoryRun;
  inspect: (id: string) => void;
  compare: (run: HistoryRun) => void;
  busy: boolean;
}) {
  const [grouped, setGrouped] = useState(true),
    [query, search] = useState(""),
    [deleted, includeDeleted] = useState(false),
    [character, filter] = useState(""),
    [sort, setSort] = useState<SortKey>("overall"),
    [desc, reverse] = useState(true),
    [expanded, setExpanded] = useState(new Set<string>()),
    [selected, check] = useState<string[]>([]),
    [restore, setRestore] = useState<HistoryRun>(),
    [deleting, setDeleting] = useState(false),
    [cleanup, showCleanup] = useState(false);
  const names = [...histories.keys()].sort((a, b) => a.localeCompare(b));
  const visible = names.filter(
    (name) => deleted || histories.get(name)![0].exists,
  );
  const activeFilter = visible.includes(character) ? character : "";
  const rows = visible
    .filter(
      (name) =>
        (grouped || !activeFilter || name === activeFilter) &&
        name.toLowerCase().includes(query.toLowerCase().trim()),
    )
    .flatMap((name) => {
      const runs = histories.get(name)!;
      return grouped ? [runs[0]] : runs;
    });
  const columns: SortKey[] = grouped
    ? ["character", "overall", "best", ...keys, "count", "created"]
    : ["character", "created", ...keys, "overall"];
  const labels: Partial<Record<SortKey, string>> = {
    character: "Name",
    overall: grouped ? "Latest Overall" : "Overall",
    best: "Best Overall",
    created: grouped ? "Last Graded Date" : "Date",
    count: "Run Count",
  };
  function changeSort(key: SortKey) {
    reverse(sort === key ? !desc : key !== "character");
    setSort(key);
  }
  function changeView(byCharacter: boolean) {
    if (byCharacter === grouped) return;
    setGrouped(byCharacter);
    setSort(byCharacter ? "overall" : "created");
    reverse(true);
    if (selected.length) filter("");
  }
  const allExpanded =
    rows.length > 0 && rows.every((r) => expanded.has(r.character));
  function toggle(targets: HistoryRun[], open: boolean) {
    const next = new Set(expanded);
    for (const { character } of targets) {
      if (open) next.add(character);
      else next.delete(character);
    }
    setExpanded(next);
  }
  async function remove(run: HistoryRun) {
    if (
      !confirm(
        `Delete ${run.character} Run #${run.number} from ${runDate(run.created)} and its snapshot? This is permanent.`,
      )
    )
      return;
    setDeleting(true);
    try {
      await api("grader/runs/" + enc(run.id), "DELETE");
      check((ids) => ids.filter((id) => id !== run.id));
      await ctx.refreshRoster();
      notify("Run deleted");
    } finally {
      setDeleting(false);
    }
  }
  function checkbox(run: HistoryRun) {
    return (
      <td onClick={(e) => e.stopPropagation()}>
        <input
          type="checkbox"
          aria-label={`Select ${run.character} run ${run.number}`}
          checked={selected.includes(run.id)}
          onChange={(e) =>
            check(
              e.target.checked
                ? [...selected, run.id]
                : selected.filter((id) => id !== run.id),
            )
          }
        />
      </td>
    );
  }
  function historyRow(item: HistoryRun) {
    const isA = primary?.id === item.id;
    const isB = secondary?.id === item.id;
    return (
      <tr
        key={item.id}
        className={
          "history-row" + (isA ? " primary-run" : isB ? " baseline-run" : "")
        }
      >
        {checkbox(item)}
        <RunMeta run={item} />
        <Scores run={item} />
        <td colSpan={2}>
          <div className="row run-actions">
            <button aria-pressed={isA} onClick={() => inspect(item.id)}>
              Inspect{isA && " · A"}
            </button>
            <button
              aria-pressed={isB}
              disabled={isA || (!primary && item.count === 1)}
              onClick={() => compare(item)}
            >
              Compare{isB && " · B"}
            </button>
            <button
              title={
                !item.has_snapshot
                  ? "Snapshot not captured for legacy run"
                  : !item.exists
                    ? "Character deleted"
                    : undefined
              }
              disabled={!item.has_snapshot || !item.exists || busy || deleting}
              onClick={() => setRestore(item)}
            >
              Diff &amp; Restore
            </button>
            <button
              className="icon"
              title="Delete"
              aria-label={`Delete ${item.character} run ${item.number}`}
              disabled={busy || deleting}
              onClick={() => remove(item)}
            >
              <Trash2 />
            </button>
          </div>
        </td>
      </tr>
    );
  }
  const Direction = desc ? ArrowDown : ArrowUp;
  const headers: Partial<Record<SortKey, string>> = {
    character: "Character",
    overall: grouped ? "Latest" : "Overall",
    best: "Best",
    count: "Runs",
    created: grouped ? "Last graded" : "Date",
  };
  const allChecked =
    rows.length > 0 && rows.every((row) => selected.includes(row.id));
  return (
    <section className="panel stack leaderboard">
      <div className="between wrap">
        <h3>
          <Trophy /> Leaderboard
        </h3>
        <div className="row view-switch">
          <button aria-pressed={grouped} onClick={() => changeView(true)}>
            By Character
          </button>
          <button aria-pressed={!grouped} onClick={() => changeView(false)}>
            All Runs
          </button>
        </div>
        <button disabled={deleting} onClick={() => showCleanup(true)}>
          <ListFilter /> Clean up runs{" "}
          {selected.length > 0 && `(${selected.length})`}
        </button>
      </div>
      <div className="row wrap board-filters">
        <div className="search">
          <Search />
          <input
            placeholder="Filter by character…"
            aria-label="Filter by character"
            value={query}
            onChange={(e) => {
              search(e.target.value);
              check([]);
            }}
          />
        </div>
        {grouped ? (
          <button
            disabled={!rows.length}
            onClick={() => toggle(rows, !allExpanded)}
          >
            {allExpanded ? "Collapse all" : "Expand all"}
          </button>
        ) : (
          <select
            aria-label="Character filter"
            value={activeFilter}
            onChange={(e) => {
              filter(e.target.value);
              check([]);
            }}
          >
            <option value="">All characters</option>
            {visible.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        )}
        <label>
          <input
            type="checkbox"
            checked={deleted}
            onChange={(e) => {
              includeDeleted(e.target.checked);
              filter("");
              check([]);
            }}
          />
          Include deleted characters
        </label>
        <div className="row sort-runs">
          <select
            aria-label="Sort by"
            value={sort}
            onChange={(e) => changeSort(e.target.value as SortKey)}
          >
            {[
              ...columns,
              ...(!grouped ? (["best", "count"] as const) : []),
            ].map((k) => (
              <option key={k} value={k}>
                {labels[k] ?? title(k)}
              </option>
            ))}
          </select>
          <button
            aria-label={desc ? "Sort ascending" : "Sort descending"}
            onClick={() => reverse(!desc)}
          >
            <Direction />
          </button>
        </div>
      </div>
      <div className="table">
        <table className={grouped ? "grouped" : undefined}>
          <thead>
            <tr>
              {grouped ? (
                <th aria-label="History" />
              ) : (
                <th>
                  <input
                    type="checkbox"
                    aria-label="Select all filtered runs"
                    checked={allChecked}
                    disabled={!rows.length}
                    onChange={() =>
                      check(allChecked ? [] : rows.map((r) => r.id))
                    }
                  />
                </th>
              )}
              {columns.map((key) => (
                <th
                  key={key}
                  aria-sort={
                    sort === key
                      ? desc
                        ? "descending"
                        : "ascending"
                      : undefined
                  }
                >
                  <button
                    title={labels[key] ?? title(key)}
                    aria-label={
                      key === "character"
                        ? "Character"
                        : (labels[key] ?? title(key))
                    }
                    onClick={() => changeSort(key)}
                  >
                    {headers[key] ?? title(key)[0]}{" "}
                    {sort === key && <Direction />}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sortRuns(rows, sort, desc).map((run) => {
              const person = ctx.people.find((p) => p.name === run.character);
              const active = grouped
                ? primary?.character === run.character
                : primary?.id === run.id;
              const open = grouped && expanded.has(run.character);
              return (
                <Fragment key={grouped ? run.character : run.id}>
                  <tr
                    className={active ? "selected" : ""}
                    onClick={() => inspect(run.id)}
                  >
                    {grouped ? (
                      <td>
                        <button
                          className="icon expand-run"
                          aria-label={`${open ? "Collapse" : "Expand"} ${run.character} history`}
                          aria-expanded={open}
                          onClick={(e) => {
                            e.stopPropagation();
                            toggle([run], !open);
                          }}
                        >
                          {open ? <ChevronDown /> : <ChevronRight />}
                        </button>
                      </td>
                    ) : (
                      checkbox(run)
                    )}
                    <td>
                      <button className="run-name" title={run.character}>
                        {person?.avatar ? (
                          <img
                            loading="lazy"
                            alt=""
                            src={`/api/characters/${enc(run.character)}/avatar?thumb=true&v=${ctx.version}`}
                          />
                        ) : (
                          <UserRound />
                        )}
                        <span>{run.character}</span>
                        {!run.exists && (
                          <small className="badge">Deleted</small>
                        )}
                      </button>
                    </td>
                    {grouped ? (
                      <>
                        <Scores run={run} summary />
                        <td>
                          <button
                            className="badge run-count"
                            aria-expanded={open}
                            onClick={(e) => {
                              e.stopPropagation();
                              toggle([run], !open);
                            }}
                          >
                            {run.count} {run.count === 1 ? "run" : "runs"}
                          </button>
                        </td>
                        <td>{runDate(run.created)}</td>
                      </>
                    ) : (
                      <>
                        <td>{runDate(run.created)}</td>
                        {keys.map((k) => (
                          <td key={k}>{run.scores[k].toFixed(1)}</td>
                        ))}
                        <td className="gold">{run.overall.toFixed(1)}</td>
                      </>
                    )}
                  </tr>
                  {open && person?.can_undo_restore && (
                    <tr className="history-row">
                      <td colSpan={columns.length + 1}>
                        <UndoRestore
                          name={run.character}
                          refresh={ctx.refreshRoster}
                        />
                      </td>
                    </tr>
                  )}
                  {open && histories.get(run.character)!.map(historyRow)}
                </Fragment>
              );
            })}
          </tbody>
        </table>
        {!rows.length && (
          <p className="empty">
            {histories.size
              ? "No matching runs."
              : "Run a scenario to compare scores."}
          </p>
        )}
      </div>
      {restore && (
        <RestoreDialog
          run={restore}
          close={() => setRestore(undefined)}
          refresh={ctx.refreshRoster}
        />
      )}
      {cleanup && (
        <CleanupDialog
          selected={selected}
          characters={names}
          close={() => showCleanup(false)}
          refresh={async () => {
            check([]);
            await ctx.refreshRoster();
          }}
        />
      )}
    </section>
  );
}

function RunMeta({ run }: { run: HistoryRun }) {
  const preset = Object.keys(scripts).find(
    (key) => scripts[key] === run.persona,
  );
  return (
    <td className="run-meta" title={preset || run.persona || "Custom"}>
      <div className="row">
        <b>Run #{run.number}</b>
        <span className="muted">
          {run.turns_count}t · {title(run.relationship_mode)}
        </span>
        {run.has_snapshot && <span className="badge">Snapshot</span>}
      </div>
      <small>{runDate(run.created)}</small>
    </td>
  );
}
