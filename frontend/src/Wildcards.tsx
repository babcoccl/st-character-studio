import { useEffect, useState } from "react";
import { Dices, Lock, LockOpen } from "lucide-react";
import { api, Row } from "./ui";
import { dimensions } from "./Providers";

type Seeds = Record<string, string>;
export function Wildcards({
  seeds,
  setSeeds,
  busy,
  locked: extLocked,
  setLocked: extSetLocked,
}: {
  seeds: Seeds;
  setSeeds: (seeds: Seeds) => void;
  busy: boolean;
  locked?: Record<string, boolean>;
  setLocked?: (locked: Record<string, boolean>) => void;
}) {
  const [innerLocked, innerPin] = useState<Record<string, boolean>>({});
  const locked = extLocked ?? innerLocked;
  const pin = extSetLocked ?? innerPin;
  const [result, show] = useState<Row>();
  const [rolling, wait] = useState(false);
  const keys = Object.keys(dimensions);
  async function roll(only?: string) {
    const keep = Object.fromEntries(
      keys
        .filter((k) => locked[k] || (only && only !== k))
        .map((k) => [k, seeds[k]]),
    );
    wait(true);
    try {
      const { rolls } = await api("drafter/roll-seeds", "POST", {
        locked: keep,
        previous: seeds,
      });
      setSeeds(rolls[0].seeds);
      show(rolls[0]);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    roll();
  }, []);
  return (
    <fieldset disabled={busy || rolling} className="stack">
      <div className="between">
        <h3>
          Wildcard traits{" "}
          {result && keys.every((k) => seeds[k] === result.seeds[k]) && (
            <small>{result.novelty_score}% novel</small>
          )}
        </h3>
        <button disabled={keys.every((k) => locked[k])} onClick={() => roll()}>
          <Dices />
          Roll all unlocked
        </button>
      </div>
      <div className="slots">
        {Object.entries(dimensions).map(([key, label]) => (
          <section
            key={key}
            className={"subpanel stack " + (locked[key] ? "pinned" : "")}
          >
            <div className="between">
              <b>{label}</b>
              <button
                className="icon"
                aria-label={"Lock " + label}
                aria-pressed={!!locked[key]}
                disabled={!seeds[key]?.trim()}
                onClick={() => pin({ ...locked, [key]: !locked[key] })}
              >
                {locked[key] ? <Lock /> : <LockOpen />}
              </button>
            </div>
            <textarea
              aria-label={label}
              rows={3}
              disabled={locked[key]}
              value={seeds[key] || ""}
              onChange={(e) => setSeeds({ ...seeds, [key]: e.target.value })}
            />
            <div className="between">
              {result && seeds[key] === result.seeds[key] ? (
                <small className={result.fresh[key] ? "ok" : "gold"}>
                  {result.fresh[key] ? "Fresh" : "Roster overlap"}
                </small>
              ) : (
                <small>{result ? "Edited" : ""}</small>
              )}
              <button
                disabled={
                  locked[key] ||
                  keys.some((k) => k !== key && !seeds[k]?.trim())
                }
                aria-label={"Re-roll " + label}
                onClick={() => roll(key)}
              >
                <Dices />
                Re-roll
              </button>
            </div>
          </section>
        ))}
      </div>
    </fieldset>
  );
}
