import { useState } from "react";
import {
  Plug,
  Plus,
  RefreshCw,
  FolderOpen,
  Save,
  WandSparkles,
  ArrowRight,
  Image,
} from "lucide-react";
import {
  Context,
  Row,
  api,
  pretty,
  Input,
  Provider,
  title,
  notify,
} from "./ui";
export function Settings({ ctx }: { ctx: Context }) {
  const [cfg, set] = useState<Row>(structuredClone(ctx.cfg));
  const change = () => {
    set({ ...cfg });
    ctx.dirty(true);
  };
  async function save() {
    const next = await api("system/config", "PUT", cfg);
    set(next);
    ctx.dirty(false);
    await ctx.refresh();
    notify("Settings saved and connections checked");
  }
  return (
    <div className="scroll">
      <main className="page narrow">
        <div className="between">
          <h1>Settings</h1>
          <button className="primary" onClick={save}>
            <RefreshCw />
            Save & test connections
          </button>
        </div>
        <section className="panel stack">
          <h3>
            <FolderOpen />
            Workspace
          </h3>
          {cfg.mock && (
            <small>
              Mock mode uses isolated paths and simulated connections.
            </small>
          )}
          <fieldset className="stack" disabled={cfg.mock}>
            {Object.keys(ctx.health.paths).map((k) => (
              <Input
                obj={cfg}
                change={change}
                key={k}
                k={k}
                label={
                  title(k) + " · " + (ctx.health.paths[k] ? "Found" : "Missing")
                }
              />
            ))}
          </fieldset>
        </section>
        <section className="panel stack">
          <h3>
            <Plug />
            ComfyUI · {ctx.health.comfy.online ? "Online" : "Offline"}
          </h3>
          <div className="grid">
            {["comfy_url", "unet", "encoder", "vae", "detector"].map((k) => (
              <Input
                obj={cfg}
                change={change}
                key={k}
                k={k}
                wide={k === "comfy_url"}
              />
            ))}
          </div>
        </section>
        <section className="panel stack">
          <div className="between">
            <h3>LLM providers</h3>
            <button
              onClick={() => {
                cfg.profiles.push({
                  name: "New provider",
                  url: "http://127.0.0.1:8080/v1",
                  model: "",
                  key: "",
                });
                change();
              }}
            >
              <Plus />
              Add profile
            </button>
          </div>
          {cfg.profiles.map((p: Row, i: number) => (
            <section className="subpanel stack" key={i}>
              <b>
                {p.name} ·{" "}
                {ctx.health.providers[i] === undefined
                  ? "Untested"
                  : ctx.health.providers[i]
                    ? "Online"
                    : "Offline"}
              </b>
              <div className="grid">
                {["name", "url", "model", "key"].map((k) => (
                  <Input
                    obj={p}
                    change={change}
                    key={k}
                    k={k}
                    type={k === "key" ? "password" : "text"}
                    label={
                      k === "key"
                        ? "API key · blank keeps key for same URL"
                        : title(k)
                    }
                  />
                ))}
              </div>
            </section>
          ))}
          {["playtest", "grading", "drafting"].map((k) => (
            <Provider
              key={k}
              cfg={cfg}
              value={cfg[k]}
              label={title(k)}
              onChange={(i) => {
                cfg[k] = i;
                change();
              }}
            />
          ))}
        </section>
        <button className="primary" onClick={save}>
          <Save />
          Save settings
        </button>
      </main>
    </div>
  );
}
const passes = [
  "Concept",
  "Profiles",
  "Prose & openings",
  "World & repertoire",
];
export function Drafter({ ctx }: { ctx: Context }) {
  const [step, setStep] = useState(0),
    [brief, setBrief] = useState(""),
    [profile, choose] = useState(ctx.cfg.drafting);
  const [options, setOptions] = useState<Row[]>([]),
    [selected, select] = useState(0),
    [json, update] = useState(""),
    [busy, wait] = useState(false);
  const [portrait, preview] = useState(""),
    [warnings, show] = useState<string[]>(),
    [saved, done] = useState("");
  async function generate(index: number) {
    wait(true);
    try {
      const result = await api("drafter/step/" + index, "POST", {
        brief,
        profile,
        concept: options[selected] || {},
        card: index > 2 ? JSON.parse(json) : {},
      });
      if (index === 1) {
        setOptions(result.concepts);
        select(0);
      } else update(pretty(result));
      setStep(index);
      show(undefined);
      preview("");
      ctx.dirty(true);
    } finally {
      wait(false);
    }
  }
  async function render() {
    wait(true);
    try {
      const r = await fetch("/api/drafter/portrait", {
        method: "POST",
        body: JSON.stringify(JSON.parse(json)),
        headers: { "Content-Type": "application/json" },
      });
      if (!r.ok) throw new Error((await r.json()).detail);
      preview(URL.createObjectURL(await r.blob()));
    } finally {
      wait(false);
    }
  }
  async function commit() {
    const result = await api(
      "drafter/commit?portrait=" + !!portrait,
      "POST",
      JSON.parse(json),
    );
    ctx.dirty(false);
    done(result.data.name);
    await ctx.refresh();
  }
  return (
    <div className="scroll">
      <main className="page narrow">
        <h1>Card drafter</h1>
        <div className="steps">
          {passes.map((s, i) => (
            <span key={s} className={i + 1 <= step ? "gold" : ""}>
              {i + 1} · {s}
            </span>
          ))}
        </div>
        {saved ? (
          <section className="panel stack">
            <h2>{saved} saved</h2>
            <button
              className="primary"
              onClick={() => {
                ctx.select(saved);
                ctx.go(2);
              }}
            >
              Send to playtest grader <ArrowRight />
            </button>
          </section>
        ) : (
          <>
            <section className="panel stack">
              <Provider
                cfg={ctx.cfg}
                label="Drafting provider"
                value={profile}
                onChange={choose}
              />
              <label>
                Character brief
                <textarea
                  rows={5}
                  placeholder="Age range, motivation, archetype, tone, setting and genre…"
                  value={brief}
                  onChange={(e) => setBrief(e.target.value)}
                />
              </label>
              {!step && (
                <button
                  className="primary"
                  disabled={busy || !brief.trim()}
                  onClick={() => generate(1)}
                >
                  <WandSparkles />
                  Pitch three concepts
                </button>
              )}
            </section>
            {step === 1 && (
              <section className="panel stack">
                {options.map((c, i) => (
                  <button
                    className={i === selected ? "chosen" : ""}
                    key={i}
                    onClick={() => select(i)}
                  >
                    {c.name} · {c.pitch}
                  </button>
                ))}
                <div className="grid">
                  {Object.keys(options[selected]).map((k) => (
                    <Input
                      key={k}
                      obj={options[selected]}
                      k={k}
                      change={() => setOptions([...options])}
                    />
                  ))}
                </div>
              </section>
            )}
            {step > 1 && (
              <section className="panel stack">
                <h3>{passes[step - 1]}</h3>
                <textarea
                  className="json"
                  aria-label="Editable draft"
                  rows={20}
                  value={json}
                  onChange={(e) => {
                    update(e.target.value);
                    show(undefined);
                    preview("");
                  }}
                />
              </section>
            )}
            {step > 0 && (
              <div className="between">
                <button disabled={busy} onClick={() => generate(step)}>
                  Regenerate pass
                </button>
                {step < 4 ? (
                  <button
                    disabled={busy}
                    className="primary"
                    onClick={() => generate(step + 1)}
                  >
                    {passes[step]}
                    <ArrowRight />
                  </button>
                ) : (
                  <button
                    disabled={busy}
                    onClick={async () =>
                      show(
                        await api<string[]>("lint", "POST", JSON.parse(json)),
                      )
                    }
                  >
                    Lint card
                  </button>
                )}
              </div>
            )}
            {step === 4 && warnings && (
              <section className="panel stack">
                {warnings.join(" · ") || "Lint passed"}
                <button disabled={busy} onClick={render}>
                  <Image />
                  Preview portrait
                </button>
                {portrait ? (
                  <img className="draftimg" src={portrait} />
                ) : (
                  <small>
                    Saving without a preview creates a plain placeholder avatar.
                  </small>
                )}
                <button disabled={busy} className="primary" onClick={commit}>
                  <Save />
                  Save card & PNG
                </button>
              </section>
            )}
            {busy && <progress />}
          </>
        )}
      </main>
    </div>
  );
}
