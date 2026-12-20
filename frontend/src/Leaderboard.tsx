import { useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ListFilter,
  Search,
  Trophy,
  UserRound,
} from "lucide-react";
import { Context, enc, title } from "./ui";
import { keys, Trend } from "./Evaluation";
import { HistoryRun, SortKey, sortRuns } from "./graderHistory";
import { CleanupDialog } from "./GraderDialogs";

export function runDate(created: string) {
  return new Date(created).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export default function Leaderboard({
  ctx,
  histories,
  primary,
  inspect,
  refresh,
}: {
  ctx: Context;
  histories: Map<string, HistoryRun[]>;
  primary?: HistoryRun;
  inspect: (id: string) => void;
  refresh: () => Promise<void>;
}) {
  const [grouped, setGrouped] = useState(true),
    [query, search] = useState(""),
    [deleted, includeDeleted] = useState(false),
    [character, filter] = useState(""),
    [sort, setSort] = useState<SortKey>("overall"),
    [desc, reverse] = useState(true),
    [selected, check] = useState<string[]>([]),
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
    check([]);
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
        <button onClick={() => showCleanup(true)}>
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
        {!grouped && (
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
        <table>
          <thead>
            <tr>
              {!grouped && (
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
              const avatar = ctx.people.find(
                (p) => p.name === run.character,
              )?.avatar;
              const active = grouped
                ? primary?.character === run.character
                : primary?.id === run.id;
              return (
                <tr
                  key={run.id}
                  className={active ? "selected" : ""}
                  onClick={() => inspect(run.id)}
                >
                  {!grouped && (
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
                  )}
                  <td>
                    <button className="run-name" title={run.character}>
                      {avatar ? (
                        <img
                          loading="lazy"
                          alt=""
                          src={`/api/characters/${enc(run.character)}/avatar?thumb=true&v=${ctx.version}`}
                        />
                      ) : (
                        <UserRound />
                      )}
                      <span>{run.character}</span>
                      {!run.exists && <small className="badge">Deleted</small>}
                    </button>
                  </td>
                  {grouped ? (
                    <>
                      <td>
                        <div className="row">
                          <b className="gold">{run.overall.toFixed(1)}</b>
                          {run.trend != null && <Trend change={run.trend} />}
                        </div>
                      </td>
                      <td>{run.best.toFixed(1)}</td>
                    </>
                  ) : (
                    <td>{runDate(run.created)}</td>
                  )}
                  {keys.map((k) => (
                    <td key={k}>{run.scores[k].toFixed(1)}</td>
                  ))}
                  {grouped ? (
                    <>
                      <td>
                        {run.count} {run.count === 1 ? "run" : "runs"}
                      </td>
                      <td>{runDate(run.created)}</td>
                    </>
                  ) : (
                    <td className="gold">{run.overall.toFixed(1)}</td>
                  )}
                </tr>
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
      {cleanup && (
        <CleanupDialog
          selected={selected}
          characters={names}
          close={() => showCleanup(false)}
          refresh={async () => {
            check([]);
            await refresh();
          }}
        />
      )}
    </section>
  );
}
