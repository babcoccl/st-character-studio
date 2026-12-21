import { useState, type ReactNode } from "react";
import { Ban, Bookmark, ChevronDown, Plus, Trash2, X } from "lucide-react";
import { api, notify, useLoad } from "./ui";
import {
  addValues,
  Constraints,
  empty,
  groups,
  mode,
  Pools,
  reset,
  selectionCount,
  summary,
} from "./traits";

type Editor = {
  rules: Constraints;
  change: (rules: Constraints) => void;
};
type Recipe = Constraints & { name: string };
const path = "drafter/constraint-presets";

function Recipes({ rules, change, invalid }: Editor & { invalid: boolean }) {
  const [version, refresh] = useState(0);
  const recipes = useLoad<Recipe[]>(path, version);
  const [name, setName] = useState("");
  const saved = recipes?.find((p) => p.name === name.trim());
  async function save(remove = false) {
    if (remove) {
      await api(path + "?name=" + encodeURIComponent(name.trim()), "DELETE");
      setName("");
    } else {
      await api(path, "POST", { ...rules, name: name.trim() });
    }
    refresh(version + 1);
    notify(remove ? "Constraint preset deleted" : "Constraint preset saved");
  }
  return (
    <div className="row wrap recipes">
      <Bookmark />
      <select
        aria-label="Load constraint preset"
        value=""
        onChange={(e) => {
          const recipe = recipes?.find((p) => p.name === e.target.value);
          if (recipe) {
            const { name, ...rules } = recipe;
            change(rules);
            setName(name);
          }
        }}
      >
        <option value="">Load preset…</option>
        {recipes?.map((p) => (
          <option key={p.name}>{p.name}</option>
        ))}
      </select>
      <input
        aria-label="Constraint preset name"
        placeholder="Preset name"
        maxLength={80}
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <button
        disabled={invalid || !name.trim() || !recipes}
        onClick={() => save()}
      >
        {saved ? "Update" : "Save"}
      </button>
      {saved && (
        <button
          className="icon danger"
          aria-label={"Delete preset " + saved.name}
          onClick={() => save(true)}
        >
          <Trash2 />
        </button>
      )}
    </div>
  );
}

function Entry({
  label,
  add,
}: {
  label: string;
  add: (value: string) => void;
}) {
  function commit(input: HTMLInputElement) {
    if (input.value.trim()) add(input.value);
    input.value = "";
  }
  return (
    <input
      aria-label={label}
      placeholder="Type values, separated by commas"
      onKeyDown={(e) => {
        if (
          !e.nativeEvent.isComposing &&
          (e.key === "Enter" || e.key === ",")
        ) {
          e.preventDefault();
          commit(e.currentTarget);
        }
      }}
      onBlur={(e) => commit(e.currentTarget)}
    />
  );
}

function Chips({
  values,
  remove,
  negative,
}: {
  values: string[];
  remove: (v: string) => void;
  negative: boolean;
}) {
  if (!values.length) return null;
  return (
    <div className="row wrap trait-chips">
      {values.map((v) => (
        <button
          key={v}
          className={negative ? "avoid" : "chosen"}
          aria-label={
            "Remove " + v + " from " + (negative ? "Do Not Include" : "Include")
          }
          onClick={() => remove(v)}
        >
          {negative && <Ban />}
          {v}
          <X />
        </button>
      ))}
    </div>
  );
}

type Side = "include" | "exclude";

function Attribute({
  label,
  field,
  options,
  rules,
  change,
  error,
  locked,
  children,
}: Editor & {
  label: string;
  field: string;
  options: string[];
  error?: string;
  locked?: boolean;
  children?: ReactNode;
}) {
  const [side, open] = useState<Side>();
  const include = rules.include[field] || [];
  const count = locked ? 1 : selectionCount(rules, field);
  const exclude = rules.exclude[field] || [];
  const selected = side === "exclude" ? exclude : include;
  function update(key: Side, values: string[]) {
    change({ ...rules, [key]: { ...rules[key], [field]: values } });
  }
  function toggle(key: Side, value: string) {
    const values = rules[key][field] || [];
    const found = values.find((v) => v.toLowerCase() === value.toLowerCase());
    update(key, found ? values.filter((v) => v !== found) : [...values, value]);
  }
  return (
    <section
      aria-label={label + " constraints"}
      className={"subpanel stack trait" + (error ? " invalid" : "")}
    >
      <div className="row wrap trait-title">
        <b>{label}</b>
        <small className={count ? "selected-mode" : ""}>
          {error ? "Conflict" : locked ? "Locked" : mode(count, !children)}
        </small>
        {!!exclude.length && (
          <small className="avoid">−{exclude.length} excluded</small>
        )}
      </div>
      {children}
      <Chips
        values={include}
        negative={false}
        remove={(v) => toggle("include", v)}
      />
      <Chips values={exclude} negative remove={(v) => toggle("exclude", v)} />
      {error && (
        <small className="error" role="alert">
          {error}
        </small>
      )}
      <div className="row wrap trait-actions">
        <button
          className="include"
          aria-expanded={side === "include"}
          aria-label={"Include " + label}
          onClick={() => open(side === "include" ? undefined : "include")}
        >
          <Plus />
          Include
        </button>
        <button
          className="exclude"
          aria-expanded={side === "exclude"}
          aria-label={"Do Not Include " + label}
          onClick={() => open(side === "exclude" ? undefined : "exclude")}
        >
          <Ban />
          Do Not Include
        </button>
      </div>
      {side && (
        <div className="row wrap quick-picks" key={side}>
          <Entry
            label={
              label +
              (side === "include" ? " custom include" : " custom exclusion")
            }
            add={(raw) => update(side, addValues(selected, raw))}
          />
          {options.map((value) => {
            const active = selected.some(
              (v) => v.toLowerCase() === value.toLowerCase(),
            );
            return (
              <button
                key={value}
                aria-pressed={active}
                className={
                  active ? (side === "exclude" ? "avoid" : "chosen") : ""
                }
                onClick={() => toggle(side, value)}
              >
                {value}
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}

export function TraitConstraints({
  rules,
  change,
  pools,
  errors,
  renderSeed,
  locked,
  onReset,
  children,
}: Editor & {
  pools: Pools;
  errors: Record<string, string>;
  renderSeed?: (key: string, label: string) => ReactNode;
  locked?: Record<string, boolean>;
  onReset?: (keys: string[]) => void;
  children?: ReactNode;
}) {
  return (
    <div className="stack constraints">
      <div className="between">
        <Recipes
          rules={rules}
          change={change}
          invalid={!!Object.keys(errors).length}
        />
        <button
          className="flat"
          onClick={() => {
            change(empty);
            onReset?.(Object.keys(pools));
          }}
        >
          Clear all constraints
        </button>
      </div>
      <small>
        Leave Include empty to roll from saved pools. One value fixes a trait.{" "}
        {renderSeed
          ? "Several limit each roll to your picks."
          : "Several cycle evenly in shuffled order."}{" "}
        Exclusions also match partial text.
      </small>
      <div className="grid guardrails">
        <div className="field">
          <b className="danger">Global Do Not Include</b>
          <Entry
            label="Global Do Not Include"
            add={(raw) =>
              change({
                ...rules,
                global_exclude: addValues(rules.global_exclude, raw),
              })
            }
          />
          <Chips
            negative
            values={rules.global_exclude}
            remove={(v) =>
              change({
                ...rules,
                global_exclude: rules.global_exclude.filter((x) => x !== v),
              })
            }
          />
        </div>
        <label>
          Optional twist / guardrail
          <textarea
            rows={1}
            value={rules.custom_twist}
            placeholder="A secret or surprise…"
            onChange={(e) => change({ ...rules, custom_twist: e.target.value })}
          />
        </label>
      </div>
      {children}
      {groups.map((group) => {
        const keys = Object.keys(group.fields);
        return (
          <details key={group.title} open>
            <summary>
              <ChevronDown />
              {group.title}
              <small>{summary(rules, keys, !renderSeed, locked)}</small>
              {keys.some((k) => errors[k]) && (
                <small className="danger">Conflict</small>
              )}
              <button
                className="flat"
                aria-label={"Clear " + group.title}
                onClick={(e) => {
                  e.preventDefault();
                  change(reset(rules, keys));
                  onReset?.(keys);
                }}
              >
                Clear
              </button>
            </summary>
            <div className="slots">
              {Object.entries(group.fields).map(([key, label]) => (
                <Attribute
                  key={key}
                  field={key}
                  locked={locked?.[key]}
                  label={label}
                  options={pools[key] || []}
                  rules={rules}
                  change={change}
                  error={errors[key]}
                >
                  {renderSeed?.(key, label)}
                </Attribute>
              ))}
            </div>
          </details>
        );
      })}
    </div>
  );
}
