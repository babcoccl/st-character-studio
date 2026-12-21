import { useState } from "react";
import {
  CheckCircle2,
  Dices,
  Plus,
  SlidersHorizontal,
  Trash2,
  X,
  Plug,
  Terminal,
  Pencil,
  Play,
} from "lucide-react";
import { api, enc, Input, Row, Provider, notify, useLoad, Strings } from "./ui";

import { groups, dimensions } from "./traits";
const routes: Record<string, string> = {
  drafter_pass_1_3_provider_id: "Creative passes (1–3)",
  drafter_pass_4_provider_id: "Deep refinement (4)",
  playtest_provider_id: "Playtest simulator",
  grader_provider_id: "Rubric grader",
  fallback_provider_id: "Fallback provider",
};

export function ProviderPanel({
  cfg,
  change,
  save,
}: {
  cfg: Row;
  change: () => void;
  save: (next: Row) => Promise<void>;
}) {
  const [edit, setEdit] = useState<Row>();
  const [results, setResults] = useState<Record<string, Row>>({});
  const [testing, setTesting] = useState("");
  const providers: Row[] = cfg.llm_providers;
  async function test(id: string) {
    setTesting(id);
    try {
      const response = await api(
        "system/providers/" + enc(id) + "/test",
        "POST",
      );
      setResults({ ...results, [id]: response });
    } finally {
      setTesting("");
    }
  }
  async function store(list: Row[]) {
    await save({ ...cfg, llm_providers: list });
    setResults({});
    setEdit(undefined);
  }
  function remove(p: Row) {
    const assigned = Object.keys(routes)
      .filter((k) => cfg.routing[k] === p.id)
      .map((k) => routes[k]);
    if (assigned.length) {
      notify(
        "Reassign these routes before deleting: " + assigned.join(", "),
        true,
      );
      return;
    }
    if (confirm("Delete " + p.name + "?"))
      store(providers.filter((item) => item.id !== p.id));
  }
  return (
    <>
      <section className="panel stack">
        <div className="between">
          <h3>
            <Plug />
            LLM providers
          </h3>
          <button
            onClick={() =>
              setEdit({
                id: crypto.randomUUID(),
                name: "",
                provider_type: "openai_http",
                base_url: "http://127.0.0.1:8080/v1",
                model: "",
                api_key: "",
                timeout_sec: 90,
                executable: "",
                args: [],
                working_dir: "",
                env_overrides: {},
                input_mode: "prompt_file",
              })
            }
          >
            <Plus />
            Add provider
          </button>
        </div>
        {providers.map((p) => {
          const result = results[p.id];
          return (
            <div key={p.id} className="subpanel stack">
              <div className="between">
                <div className="row">
                  <span
                    className={
                      "badge " +
                      (p.provider_type === "cli_command" ? "l1" : "l2")
                    }
                  >
                    {p.provider_type === "cli_command" ? "CLI" : "HTTP"}
                  </span>
                  <b>{p.name}</b>
                </div>
                <div className="row">
                  <button disabled={!!testing} onClick={() => test(p.id)}>
                    <Play />
                    {testing === p.id ? "Testing…" : "Test provider"}
                  </button>
                  <button
                    aria-label={"Edit " + p.name}
                    onClick={() => setEdit(structuredClone(p))}
                  >
                    <Pencil />
                  </button>
                  <button
                    aria-label={"Delete " + p.name}
                    onClick={() => remove(p)}
                  >
                    <Trash2 />
                  </button>
                </div>
              </div>
              <small>
                {p.provider_type === "cli_command"
                  ? p.executable + " · " + p.input_mode
                  : p.base_url + " · " + p.model}{" "}
                · {p.timeout_sec}s
              </small>
              {result &&
                (result.ok ? (
                  <span className="row ok">
                    <CheckCircle2 />
                    {cfg.mock ? "Simulated" : "Connected"} · {result.latency_ms}{" "}
                    ms
                  </span>
                ) : (
                  <div className="error">
                    {result.error}
                    <pre>{result.raw_preview}</pre>
                  </div>
                ))}
            </div>
          );
        })}
      </section>
      <section className="panel stack">
        <h3>
          <SlidersHorizontal />
          Task routing
        </h3>
        <div className="grid">
          {Object.entries(routes).map(([k, label]) => (
            <Provider
              key={k}
              cfg={cfg}
              label={label}
              value={cfg.routing[k]}
              onChange={(id) => {
                cfg.routing[k] = id;
                change();
              }}
            />
          ))}
          <label>
            <input
              type="checkbox"
              checked={cfg.routing.auto_fallback_on_error}
              onChange={(e) => {
                cfg.routing.auto_fallback_on_error = e.target.checked;
                change();
              }}
            />
            Auto-fallback on CLI error or timeout
          </label>
        </div>
      </section>
      {edit && (
        <ProviderForm
          initial={edit}
          close={() => setEdit(undefined)}
          submit={(p) =>
            store(
              providers.some((v) => v.id === p.id)
                ? providers.map((v) => (v.id === p.id ? p : v))
                : [...providers, p],
            )
          }
        />
      )}
    </>
  );
}

function ProviderForm({
  initial,
  submit,
  close,
}: {
  initial: Row;
  submit: (provider: Row) => Promise<void>;
  close: () => void;
}) {
  const [p, set] = useState(initial);
  const [env, editEnv] = useState(
    JSON.stringify(initial.env_overrides, null, 2),
  );
  const [saving, wait] = useState(false);
  const cli = p.provider_type === "cli_command";
  const change = () => set({ ...p });
  function addArg(value: string) {
    set({ ...p, args: [...p.args, value] });
  }
  async function commit() {
    wait(true);
    try {
      const values = cli ? JSON.parse(env) : {};
      if (
        !values ||
        Array.isArray(values) ||
        typeof values !== "object" ||
        Object.values(values).some((v) => typeof v !== "string")
      )
        throw Error("Use a JSON object of environment strings");
      const common = {
        id: p.id,
        name: p.name,
        provider_type: p.provider_type,
        timeout_sec: p.timeout_sec,
      };
      await submit(
        cli
          ? {
              ...common,
              executable: p.executable,
              args: p.args,
              working_dir: p.working_dir,
              input_mode: p.input_mode,
              env_overrides: values,
            }
          : {
              ...common,
              base_url: p.base_url,
              api_key: p.api_key,
              model: p.model,
            },
      );
    } finally {
      wait(false);
    }
  }
  return (
    <div className="overlay modal">
      <section
        className="panel stack"
        role="dialog"
        aria-label="Provider settings"
      >
        <div className="between">
          <h3>
            <Terminal />
            Provider settings
          </h3>
          <button onClick={close} title="Close">
            <X />
          </button>
        </div>
        <div className="grid">
          <Input obj={p} k="name" label="Provider name" change={change} />
          <label>
            Provider type
            <select
              value={p.provider_type}
              onChange={(e) => set({ ...p, provider_type: e.target.value })}
            >
              <option value="openai_http">OpenAI HTTP</option>
              <option value="cli_command">CLI command</option>
            </select>
          </label>
          <Input
            obj={p}
            k="timeout_sec"
            label="Timeout (seconds)"
            type="number"
            min={1}
            change={change}
          />
          {cli ? (
            <>
              <Input
                obj={p}
                k="input_mode"
                options={["prompt_file", "stdin", "arg"]}
                change={change}
              />
              <Input
                obj={p}
                k="executable"
                label="Executable"
                change={change}
              />
              <Input
                obj={p}
                k="working_dir"
                label="Working directory (optional)"
                change={change}
              />
            </>
          ) : (
            <>
              <Input obj={p} k="base_url" label="Base URL" change={change} />
              <Input obj={p} k="model" change={change} />
              <Input
                obj={p}
                k="api_key"
                label="API key · blank keeps current key"
                type="password"
                change={change}
              />
            </>
          )}
        </div>
        {cli && (
          <>
            <div className="between">
              <b>Arguments</b>
              <div className="row">
                {["{prompt_file}", "{prompt}"].map((v) => (
                  <button key={v} onClick={() => addArg(v)}>
                    {v}
                  </button>
                ))}
                <button onClick={() => addArg("")}>
                  <Plus />
                  Argument
                </button>
              </div>
            </div>
            {p.args.map((v: string, i: number) => (
              <div className="row" key={i}>
                <input
                  value={v}
                  aria-label={"Argument " + (i + 1)}
                  onChange={(e) => {
                    p.args[i] = e.target.value;
                    change();
                  }}
                />
                <button
                  aria-label={"Remove argument " + (i + 1)}
                  onClick={() => {
                    p.args.splice(i, 1);
                    change();
                  }}
                >
                  <Trash2 />
                </button>
              </div>
            ))}
            <small>
              One argument per row.{" "}
              {p.input_mode === "stdin"
                ? "The prompt is piped to stdin."
                : "Include " +
                  (p.input_mode === "arg" ? "{prompt}" : "{prompt_file}") +
                  " once."}
            </small>
            <details>
              <summary>Environment overrides</summary>
              <textarea
                rows={4}
                aria-label="Environment JSON"
                value={env}
                onChange={(e) => editEnv(e.target.value)}
              />
              <small>
                Blank values retain saved overrides for the same executable.
              </small>
            </details>
          </>
        )}
        <button className="primary" disabled={saving} onClick={commit}>
          Save provider
        </button>
      </section>
    </div>
  );
}

export function PoolEditor() {
  const pools = useLoad<Record<string, string[]>>("drafter/concept-pools");
  const [editing, set] = useState<Record<string, string[]>>();
  const [key, select] = useState("hair_color");
  async function save() {
    if (
      !editing ||
      Object.entries(editing).some(
        ([field, pool]) =>
          (!pool.length && field !== "distinguishing_features") ||
          pool.some((item) => !item.trim()),
      )
    )
      throw Error(
        "Fill in each entry. Only the optional features pool can be empty.",
      );
    const result = await api<Record<string, string[]>>(
      "drafter/concept-pools",
      "PUT",
      editing,
    );
    Object.assign(pools!, result);
    set(undefined);
    notify("Concept pools saved");
  }
  return (
    <section className="panel between">
      <h3>
        <Dices />
        Concept pools
      </h3>
      <button disabled={!pools} onClick={() => set(structuredClone(pools))}>
        Edit pools
      </button>
      {editing && (
        <div className="overlay modal">
          <section
            className="panel stack"
            role="dialog"
            aria-label="Concept pools"
          >
            <div className="between">
              <h3>Concept pools</h3>
              <button title="Close" onClick={() => set(undefined)}>
                <X />
              </button>
            </div>
            <div className="pool-editor">
              <div className="stack">
                {groups.map((group) => (
                  <div key={group.pools}>
                    <h3>{group.pools}</h3>
                    {Object.entries(group.fields).map(([k, label]) => (
                      <button
                        className={k === key ? "chosen" : "flat"}
                        key={k}
                        aria-pressed={k === key}
                        onClick={() => select(k)}
                      >
                        {label}
                        <small>{editing[k].length}</small>
                      </button>
                    ))}
                  </div>
                ))}
              </div>
              <div className="pool-values">
                {key === "distinguishing_features" && (
                  <small>
                    Leave this pool empty to skip features on random rolls.
                  </small>
                )}
                <Strings
                  key={key}
                  values={editing[key]}
                  label={dimensions[key]}
                  change={() => set({ ...editing })}
                />
              </div>
            </div>
            <button className="primary" onClick={save}>
              Save pools
            </button>
          </section>
        </div>
      )}
    </section>
  );
}
