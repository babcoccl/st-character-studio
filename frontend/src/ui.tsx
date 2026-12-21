import { useState, useEffect, useRef, ReactNode } from "react";
import { X, Plus, Trash2, Copy, ArrowUp, ArrowDown } from "lucide-react";
export type Row = Record<string, any>;
export type Person = {
  name: string;
  archetype?: string;
  avatar: string | null;
  tags: string[];
  score: number | null;
  lora: number;
  lint: number;
  tweak_rounds: number;
  can_revert: boolean;
  can_undo_restore?: boolean;
};
export type BatchSelection = { id: string; character: string };
export type Context = {
  people: Person[];
  person?: Person;
  name: string;
  select: (name: string) => void;
  refresh: () => Promise<void>;
  refreshRoster: () => Promise<void>;
  cfg: Row;
  health: Row;
  version: number;
  go: (p: number) => void;
  dirty: (d: boolean) => void;
  isDirty: boolean;
  leave: () => boolean;
  drafterMode: "single" | "batch";
  setDrafterMode: (mode: "single" | "batch") => void;
  returnToBatch: boolean;
  batch: BatchSelection;
  selectBatch: (batch: BatchSelection) => void;
  initialRunId: string;
  openFromBatch: (page: number, character: string, runId?: string) => void;
  backToBatch: () => void;
};
export const enc = encodeURIComponent;
export const pretty = (v: unknown) => JSON.stringify(v, null, 2);
export const title = (s: string) =>
  s.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
export const notify = (message: string, error = false) =>
  window.dispatchEvent(
    new CustomEvent("notice", { detail: { message, error } }),
  );
export async function api<T = Row>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const form = body instanceof FormData;
  const res = await fetch("/api/" + path, {
    method,
    headers: form || !body ? {} : { "Content-Type": "application/json" },
    body: form ? body : JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok)
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : JSON.stringify(data.detail),
    );
  return data;
}
export function useLoad<T>(path: string, version = 0) {
  const [result, set] = useState<{ path: string; data: T }>();
  useEffect(() => {
    let active = true;
    if (path)
      api<T>(path).then((x) => {
        if (active) set({ path, data: x });
      });
    return () => {
      active = false;
    };
  }, [path, version]);
  // Keep the current view mounted during refreshes, never across different keys.
  return path && result?.path === path ? result.data : undefined;
}
export function useJob() {
  const [job, set] = useState<Row>();
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const busy = !!job && ["pending", "running"].includes(job.status);
  async function poll(job_id: string, onUpdate?: (j: Row) => void) {
    while (mounted.current) {
      const result = await api("jobs/" + job_id);
      if (!mounted.current) return undefined;
      set(result);
      onUpdate?.(result);
      if (result.status === "completed") return result.result;
      if (result.status === "failed") throw new Error(result.error);
      await new Promise((r) => setTimeout(r, 500));
    }
    return undefined;
  }
  async function start(
    path: string,
    body: Row,
    onUpdate?: (j: Row) => void,
  ) {
    set({ status: "pending", current: 0, total: 1, logs: [] });
    try {
      const { job_id } = await api(path, "POST", body);
      return await poll(job_id, onUpdate);
    } catch (error) {
      if (mounted.current) set(undefined);
      throw error;
    }
  }
  async function attach(job_id: string, onUpdate?: (j: Row) => void) {
    try {
      return await poll(job_id, onUpdate);
    } catch (error) {
      if (mounted.current) set(undefined);
      throw error;
    }
  }
  async function cancel() {
    if (job?.job_id && busy) {
      await api("jobs/" + job.job_id + "/cancel", "POST");
    }
  }
  const progress = job && (
    <div className="progress">
      <span>
        {job.logs.at(-1) || "Queued"} · {job.current}/{job.total}
      </span>
      <progress value={job.current} max={job.total} />
    </div>
  );
  return { busy, job, start, attach, cancel, progress };
}
export function Field({
  label,
  children,
  wide = false,
}: {
  label: string;
  children: ReactNode;
  wide?: boolean;
}) {
  return (
    <div className={wide ? "field wide" : "field"}>
      <span>{label}</span>
      {children}
    </div>
  );
}
export function Input({
  obj,
  k,
  change,
  label = title(k),
  rows,
  options,
  wide,
  type,
  min,
  max,
  step,
}: {
  obj: Row;
  k: string;
  change: () => void;
  label?: string;
  rows?: number;
  options?: string[];
  wide?: boolean;
  type?: string;
  min?: number;
  max?: number;
  step?: number;
}) {
  const attrs = {
    "aria-label": label,
    value: obj[k] ?? "",
    onChange: (
      e: React.ChangeEvent<
        HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement
      >,
    ) => {
      obj[k] =
        type === "number" || type === "range"
          ? Number(e.target.value)
          : e.target.value;
      change();
    },
  };
  return (
    <Field label={label} wide={wide}>
      {rows ? (
        <textarea rows={rows} {...attrs} />
      ) : options ? (
        <select {...attrs}>
          {[...new Set([obj[k] || "", ...options])].map((o) => (
            <option key={o} value={o}>
              {o || "None"}
            </option>
          ))}
        </select>
      ) : type === "range" ? (
        <div className="row">
          <input type="range" min={min} max={max} step={step} {...attrs} />
          <code>{attrs.value}</code>
        </div>
      ) : (
        <input type={type} min={min} max={max} step={step} {...attrs} />
      )}
    </Field>
  );
}
export function Chips({
  obj,
  k,
  change,
  label = title(k),
}: {
  obj: Row;
  k: string;
  change: () => void;
  label?: string;
}) {
  const [value, set] = useState("");
  const values: string[] = obj[k] || [];
  function add() {
    if (value.trim() && !values.includes(value.trim())) {
      obj[k] = [...values, value.trim()];
      change();
    }
    set("");
  }
  return (
    <Field label={label}>
      <div className="chips">
        {values.map((v, i) => (
          <button
            key={i}
            onClick={() => {
              values.splice(i, 1);
              change();
            }}
          >
            {v}
            <X size={12} />
          </button>
        ))}
        <input
          aria-label={label}
          value={value}
          placeholder="+ Add"
          onChange={(e) => set(e.target.value)}
          onBlur={add}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add();
            }
          }}
        />
      </div>
    </Field>
  );
}
export function Strings({
  values,
  label,
  change,
  preview = false,
}: {
  values: string[];
  label: string;
  change: () => void;
  preview?: boolean;
}) {
  return (
    <div className="stack wide">
      <div className="between">
        <b>{label}</b>
        <button
          onClick={() => {
            values.push("");
            change();
          }}
        >
          <Plus />
          Add
        </button>
      </div>
      {values.map((v, i) => (
        <div key={i}>
          <div className="row">
            <textarea
              aria-label={label + " " + (i + 1)}
              rows={preview ? 5 : 2}
              value={v}
              onChange={(e) => {
                values[i] = e.target.value;
                change();
              }}
            />
            {[-1, 1].map((delta) => (
              <button
                className="icon"
                title={delta < 0 ? "Move up" : "Move down"}
                key={delta}
                disabled={!values[i + delta] && values[i + delta] !== ""}
                onClick={() => {
                  values.splice(i + delta, 0, ...values.splice(i, 1));
                  change();
                }}
              >
                {delta < 0 ? <ArrowUp /> : <ArrowDown />}
              </button>
            ))}
            <button
              title="Delete"
              className="icon"
              onClick={() => {
                values.splice(i, 1);
                change();
              }}
            >
              <Trash2 />
            </button>
          </div>
          {preview && <Pick text={v} />}
        </div>
      ))}
    </div>
  );
}
export function resolve(text: string) {
  return text.replace(/\{\{pick::([^{}]+)\}\}/g, (_, s: string) => {
    const choices = s.split("::");
    return choices[Math.floor(Math.random() * choices.length)];
  });
}
export function Pick({ text }: { text: string }) {
  const [sample, set] = useState("");
  return text.includes("{{pick::") ? (
    <div className="preview">
      {text
        .split(/(\{\{pick::[^{}]+\}\})/g)
        .map((p, i) => (i % 2 ? <mark key={i}>{p}</mark> : p))}{" "}
      <button onClick={() => set(resolve(text))}>Sample</button>
      <p>{sample}</p>
    </div>
  ) : null;
}
export function Records({
  items,
  fields,
  label,
  change,
  children,
}: {
  items: Row[];
  fields: string[];
  label: string;
  change: () => void;
  children?: (item: Row) => ReactNode;
}) {
  return (
    <section className="panel stack">
      <div className="between">
        <h3>{label}</h3>
        <button
          onClick={() => {
            items.push(Object.fromEntries(fields.map((k) => [k, ""])));
            change();
          }}
        >
          <Plus />
          Add
        </button>
      </div>
      {items.map((item, i) => (
        <div key={i} className="subpanel stack">
          <div className="between">
            <b>{item.name || item.vibe || label + " " + (i + 1)}</b>
            <div className="row">
              <button
                onClick={() => {
                  const copy = structuredClone(item);
                  if ("id" in copy)
                    copy.id = Math.max(...items.map((x) => x.id ?? 0)) + 1;
                  items.splice(i + 1, 0, copy);
                  change();
                }}
              >
                <Copy />
                Duplicate
              </button>
              <button
                title="Delete"
                onClick={() => {
                  items.splice(i, 1);
                  change();
                }}
              >
                <Trash2 />
              </button>
            </div>
          </div>
          <div className="grid">
            {fields.map((k) => (
              <Input key={k} obj={item} k={k} change={change} />
            ))}
            {children?.(item)}
          </div>
        </div>
      ))}
    </section>
  );
}
export function Selector({ ctx }: { ctx: Context }) {
  return (
    <select
      className="selector"
      aria-label="Character"
      value={ctx.name}
      onChange={(e) => ctx.select(e.target.value)}
    >
      {ctx.people.map((p) => (
        <option key={p.name}>{p.name}</option>
      ))}
    </select>
  );
}
export function Badge({ level }: { level: number }) {
  return (
    <small className={"badge l" + level}>
      {level ? "v" + level + " LoRA" : "No LoRA"}
    </small>
  );
}
export function Provider({
  cfg,
  value,
  onChange,
  label,
}: {
  cfg: Row;
  value: string;
  onChange: (id: string) => void;
  label: string;
}) {
  return (
    <Field label={label}>
      <select
        value={value}
        aria-label={label}
        onChange={(e) => onChange(e.target.value)}
      >
        {cfg.llm_providers.map((p: Row) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </select>
    </Field>
  );
}
