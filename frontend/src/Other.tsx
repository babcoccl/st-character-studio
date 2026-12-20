import { useState } from "react";
import { Execution, Refine } from "./Refine";
import { WardrobeCatalog } from "./WardrobeCatalog";
import { Batch } from "./Batch";
import { ProviderPanel, PoolEditor } from "./Providers";
import { Wildcards } from "./Wildcards";
import {
  Plug,
  RefreshCw,
  FolderOpen,
  Save,
  WandSparkles,
  ArrowRight,
  Image,
  Layers,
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
  async function save(settings: Row) {
    const next = await api("system/config", "PUT", settings);
    set(next);
    if (next.cards_dir !== ctx.cfg.cards_dir)
      ctx.selectBatch({ id: "", character: "" });
    ctx.dirty(false);
    await ctx.refresh();
    notify("Settings saved and connections checked");
  }
  return (
    <div className="scroll">
      <main className="page narrow">
        <div className="between">
          <h1>Settings</h1>
          <button className="primary" onClick={() => save(cfg)}>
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
          <WardrobeCatalog label="Browse wardrobe catalog" />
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
        <ProviderPanel cfg={cfg} change={change} save={save} />
        <PoolEditor />
        <button className="primary" onClick={() => save(cfg)}>
          <Save />
          Save settings
        </button>
      </main>
    </div>
  );
}
const passes = ["Concept", "Profiles", "Prose & openings", "Deep refinement"];
export function Drafter({ ctx }: { ctx: Context }) {
  const mode = ctx.drafterMode;
  const setMode = ctx.setDrafterMode;
  const [step, setStep] = useState(0),
    [brief, setBrief] = useState(""),
    [seeds, setSeeds] = useState<Record<string, string>>({}),
    [locked, setLocked] = useState<Record<string, boolean>>({}),
    [overrides, choose] = useState<Record<number, string>>({}),
    [last, track] = useState<Row>(),
    [review, refine] = useState<Row>();
  const next = Math.min(step + 1, 4);
  const provider = (i: number) =>
    overrides[i] ||
    (i === 4
      ? ctx.cfg.routing.drafter_pass_4_provider_id
      : ctx.cfg.routing.drafter_pass_1_3_provider_id);
  const [options, setOptions] = useState<Row[]>([]),
    [selected, select] = useState(0),
    [json, update] = useState(""),
    [busy, wait] = useState(false);
  const [portrait, preview] = useState(""),
    [warnings, show] = useState<string[]>(),
    [saved, done] = useState("");
  async function generate(index: number) {
    if (index === 4) {
      const draft = JSON.parse(json);
      if (typeof draft?.data?.name !== "string" || !draft.data.name.trim()) {
        notify(
          "Restore data.name in the editable draft before refinement.",
          true,
        );
        return;
      }
      refine(draft);
      return;
    }
    wait(true);
    try {
      const result = await api("drafter/step/" + index, "POST", {
        custom_twist: brief,
        seeds,
        pinned_dimensions: Object.keys(locked).filter((k) => locked[k]),
        provider_id: provider(index),
        concept: options[selected] || {},
        card: index > 2 ? JSON.parse(json) : {},
      });
      if (index === 1) {
        setOptions(result.concepts);
        select(0);
      } else update(pretty(result.card));
      track(result);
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
      <main className={mode === "batch" ? "page factory" : "page narrow"}>
        <div className="between">
          <h1>{mode === "batch" ? "Batch factory" : "Card drafter"}</h1>
          <div className="row">
            <button
              type="button"
              className={mode === "single" ? "chosen" : ""}
              onClick={() => setMode("single")}
            >
              <WandSparkles />
              Single card
            </button>
            <button
              type="button"
              className={mode === "batch" ? "chosen" : ""}
              onClick={() => setMode("batch")}
            >
              <Layers />
              Batch factory
            </button>
          </div>
        </div>
        {mode === "batch" ? (
          <Batch ctx={ctx} />
        ) : (
          <>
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
                <section className="panel between routing">
                  <Provider
                    cfg={ctx.cfg}
                    label={"Pass " + next + " provider"}
                    value={provider(next)}
                    onChange={(id) => {
                      choose({ ...overrides, [next]: id });
                      ctx.dirty(true);
                    }}
                  />
                  <Execution cfg={ctx.cfg} result={last} />
                </section>
                {step <= 1 && (
                  <section className="panel stack">
                    <Wildcards
                      seeds={seeds}
                      setSeeds={(values) => {
                        // The initial automatic roll is the untouched default.
                        if (Object.keys(seeds).length) ctx.dirty(true);
                        setSeeds(values);
                      }}
                      locked={locked}
                      setLocked={(values) => {
                        setLocked(values);
                        ctx.dirty(true);
                      }}
                      busy={busy}
                    />
                    <label>
                      Optional twist / guardrail
                      <textarea
                        rows={2}
                        placeholder="A secret, a boundary or a surprising connection…"
                        value={brief}
                        onChange={(e) => {
                          setBrief(e.target.value);
                          ctx.dirty(true);
                        }}
                      />
                    </label>
                    {!step && (
                      <button
                        className="primary"
                        disabled={
                          busy ||
                          Object.keys(seeds).length !== 6 ||
                          Object.values(seeds).some((v) => !v.trim())
                        }
                        onClick={() => generate(1)}
                      >
                        <WandSparkles />
                        Pitch three concepts
                      </button>
                    )}
                  </section>
                )}
                {review && (
                  <Refine
                    ctx={ctx}
                    card={review}
                    initialProvider={provider(4)}
                    close={() => refine(undefined)}
                    apply={(card, meta) => {
                      choose({ ...overrides, 4: meta.requestedProvider });
                      update(pretty(card));
                      track(meta);
                      setStep(4);
                      show(undefined);
                      preview("");
                      refine(undefined);
                      ctx.dirty(true);
                    }}
                  />
                )}
                {step === 1 && (
                  <section className="panel stack">
                    {options.map((c, i) => (
                      <button
                        className={"pitch" + (i === selected ? " chosen" : "")}
                        key={i}
                        onClick={() => select(i)}
                      >
                        <strong>{c.name}</strong>
                        <span>{c.pitch}</span>
                      </button>
                    ))}
                    <div className="grid">
                      {Object.keys(options[selected]).map((k) => {
                        const val = String(options[selected][k] ?? "");
                        const multiline = k === "pitch" || val.length > 60;
                        return (
                          <Input
                            key={k}
                            obj={options[selected]}
                            k={k}
                            rows={multiline ? 4 : undefined}
                            wide={multiline}
                            change={() => setOptions([...options])}
                          />
                        );
                      })}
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
                    <button
                      disabled={busy}
                      onClick={() => generate(step)}
                      title={"Pass " + step + " · " + provider(step)}
                    >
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
          </>
        )}
      </main>
    </div>
  );
}
