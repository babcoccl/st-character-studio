import { useEffect, useState } from "react";
import { Dices, Lock, LockOpen, WandSparkles } from "lucide-react";
import { api, useLoad } from "./ui";
import { TraitConstraints } from "./TraitConstraints";
import {
  allowed,
  conflicts,
  Constraints,
  dimensions,
  Pools,
  selectionCount,
} from "./traits";

export type Roll = {
  seeds: Record<string, string>;
  fresh: Record<string, boolean>;
  novelty_score: number;
};

const keys = Object.keys(dimensions);

export function Wildcards({
  result,
  setResult,
  rules,
  change,
  busy,
  locked,
  setLocked,
  pitch,
}: {
  result?: Roll;
  setResult: (value: Roll) => void;
  rules: Constraints;
  change: (value: Constraints) => void;
  busy: boolean;
  locked: Record<string, boolean>;
  setLocked: (value: Record<string, boolean>) => void;
  pitch?: () => void;
}) {
  const pools = useLoad<Pools>("drafter/concept-pools");
  const [rolling, wait] = useState(false);
  const seeds = result?.seeds || {};
  const errors = conflicts(rules, pools || {});
  const invalid = !pools || !!Object.keys(errors).length;
  const current = (key: string) =>
    seeds[key] !== undefined && allowed(rules, key, seeds[key]);
  const ready = keys.every(current);

  async function roll(only?: string) {
    const keep = Object.fromEntries(
      keys
        .filter((k) => current(k) && (locked[k] || (only && k !== only)))
        .map((k) => [k, seeds[k]]),
    );
    wait(true);
    try {
      const { rolls } = await api<{ rolls: Roll[] }>(
        "drafter/roll-seeds",
        "POST",
        {
          ...rules,
          locked: keep,
          previous: seeds,
        },
      );
      setResult(rolls[0]);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    if (!result) roll();
  }, []);

  return (
    <fieldset disabled={busy || rolling} className="stack">
      <TraitConstraints
        rules={rules}
        locked={locked}
        pools={pools || {}}
        errors={errors}
        change={(next) => {
          const unlocked = keys.filter(
            (k) => locked[k] && !allowed(next, k, seeds[k]),
          );
          if (unlocked.length)
            setLocked({
              ...locked,
              ...Object.fromEntries(unlocked.map((k) => [k, false])),
            });
          change(next);
        }}
        onReset={(keys) =>
          setLocked({
            ...locked,
            ...Object.fromEntries(keys.map((k) => [k, false])),
          })
        }
        renderSeed={(key, label) => {
          const fixed = selectionCount(rules, key) === 1;
          const active = current(key);
          return (
            <div className="seed">
              <div>
                <input
                  aria-label={label}
                  value={active ? seeds[key] || "None" : "Roll required"}
                  readOnly
                  title={active ? seeds[key] : ""}
                />
                {active && result && (
                  <small className={result.fresh[key] ? "ok" : "gold"}>
                    {result.fresh[key] ? "Fresh" : "Roster overlap"}
                  </small>
                )}
              </div>
              <button
                className="icon"
                title={"Re-roll " + label}
                aria-label={"Re-roll " + label}
                disabled={invalid || locked[key] || (fixed && active)}
                onClick={() => roll(key)}
              >
                <Dices />
              </button>
              <button
                className={"icon" + (locked[key] || fixed ? " chosen" : "")}
                aria-label={"Lock " + label}
                title={
                  fixed ? "Fixed by Include" : locked[key] ? "Unlock" : "Lock"
                }
                aria-pressed={!!locked[key] || fixed}
                disabled={fixed || !active}
                onClick={() => setLocked({ ...locked, [key]: !locked[key] })}
              >
                {locked[key] || fixed ? <Lock /> : <LockOpen />}
              </button>
            </div>
          );
        }}
      >
        <div className="between">
          <h3>
            Rolled traits{" "}
            {result && ready && <small>{result.novelty_score}% novel</small>}
          </h3>
          {!ready && !!result && (
            <small className="gold">Roll to apply your changes</small>
          )}
          <button
            disabled={
              invalid ||
              keys.every(
                (k) =>
                  locked[k] || (selectionCount(rules, k) === 1 && current(k)),
              )
            }
            onClick={() => roll()}
          >
            <Dices />
            Roll all unlocked
          </button>
        </div>
      </TraitConstraints>
      {pitch && (
        <button
          className="primary"
          disabled={invalid || !ready}
          onClick={pitch}
        >
          <WandSparkles />
          Pitch three concepts
        </button>
      )}
    </fieldset>
  );
}
