import { useState, useEffect } from "react";
import {
  ArrowLeft,
  Undo2,
  ChevronLeft,
  ChevronRight,
  X,
  Trash2,
  Dices,
  Images,
  Combine,
  Play,
  Save,
  ZoomIn,
} from "lucide-react";
import {
  api,
  Context,
  Row,
  Input,
  Selector,
  notify,
  enc,
  useJob,
  Badge,
} from "./ui";
const stages = ["stage1", "stage2", "v2"];
const labels = ["Stage 1", "Stage 2 candidates", "Merged v2"];
export default function Dataset({ ctx }: { ctx: Context }) {
  const { name, health } = ctx;
  const base = "datasets/" + enc(name);
  const [data, setData] = useState<Row>(),
    [stage, setStage] = useState("stage1"),
    [mode, setMode] = useState("stage1");
  const [index, open] = useState(-1),
    [size, zoom] = useState(174),
    [caption, edit] = useState(""),
    [commands, show] = useState(""),
    [preview, setPreview] = useState(0);
  const [options, set] = useState<Row>({
    count: 4,
    facedetailer_denoise: 0.22,
    codeformer_weight: 0.55,
    fix_black: true,
    strength: 0.72,
    secondary_strength: 0.4,
    lora: name.toLowerCase().replaceAll(" ", "_") + "_zit.safetensors",
    secondary: "",
  });
  const { busy, start, progress } = useJob();
  async function load() {
    const d = await api(base);
    setData(d);
    return d;
  }
  useEffect(() => {
    if (name) load();
  }, [name]);
  const frames: Row[] = data?.[stage].items || [];
  const frame = frames[index];
  const path = base + "/" + stage;
  const src = (f: Row) =>
    "/api/" + path + "/image/" + enc(f.filename) + "?v=" + f.version;
  useEffect(() => edit(frame?.caption || ""), [frame]);
  const [moving, lock] = useState(false);
  async function remove() {
    if (!frame || moving) return;
    lock(true);
    try {
      await api(path + "/item/" + enc(frame.stem), "DELETE");
      const d = await load();
      open(Math.min(index, d[stage].items.length - 1));
    } finally {
      lock(false);
    }
  }
  async function undo() {
    if (moving || !data?.[stage].trash) return;
    lock(true);
    try {
      const stem = await api<string>(path + "/undo", "POST");
      const d = await load();
      if (index >= 0)
        open(d[stage].items.findIndex((f: Row) => f.stem === stem));
    } finally {
      lock(false);
    }
  }
  async function run(single = false) {
    if (busy) return;
    const merged = single && stage === "v2";
    const target = merged
      ? frame.stem.startsWith("s1_")
        ? "stage1"
        : "stage2"
      : single
        ? stage
        : mode;
    const body = single
      ? {
          ...options,
          merged,
          frame_index: Number(frame.stem.match(/\d+$/)?.[0] || index),
          stem: frame.stem,
          seed_base: null,
          facedetailer_denoise: null,
        }
      : options;
    if (
      !single &&
      target !== "portrait" &&
      data?.[target].items.length &&
      !confirm("Replace matching frame numbers and captions?")
    )
      return;
    await start(base + "/generate/" + target, body);
    if (target === "portrait") setPreview(Date.now());
    else {
      if (!merged) setStage(target);
      await load();
    }
    notify("Render complete");
  }
  function move(delta: number) {
    open((index + frames.length + delta) % frames.length);
  }
  useEffect(() => {
    if (!frame) return;
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") {
        open(-1);
        return;
      }
      if (e.target instanceof HTMLTextAreaElement || moving || busy) return;
      switch (e.key.toLowerCase()) {
        case "arrowleft":
          move(-1);
          break;
        case "arrowright":
          move(1);
          break;
        case "delete":
        case "d":
          remove();
          break;
        case "z":
          undo();
          break;
        case "r":
          run(true);
          break;
        default:
          return;
      }
      e.preventDefault();
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });
  if (!name)
    return <p className="empty">Select or create a character first.</p>;
  if (!data) return null;
  const count1 = data.stage1.items.length,
    count2 = data.stage2.items.length;
  const balance = Math.round((100 * count1) / Math.max(1, count1 + count2));
  function input(k: string, label: string, min: number, max: number, step = 1) {
    return (
      <Input
        obj={options}
        {...{ k, label, min, max, step }}
        type="number"
        change={() => set({ ...options })}
      />
    );
  }
  const loras: string[] = health.comfy.loras;
  const installed = (suffix: string) =>
    loras.some(
      (f) =>
        f.replaceAll("\\", "/").split("/").pop() ===
        name.toLowerCase().replaceAll(" ", "_") + suffix + "_zit.safetensors",
    );
  return (
    <div className="scroll">
      <main className="page">
        <div className="between">
          <div className="row wrap">
            {ctx.returnToBatch && (
              <button className="chosen" onClick={ctx.backToBatch}>
                <ArrowLeft /> Back to Batch Workbench
              </button>
            )}
            <h1>Dataset studio</h1>
          </div>
          <div className="row">
            <span className="muted">
              ComfyUI ·{" "}
              {health.comfy.online ? health.comfy.queue + " queued" : "Offline"}
            </span>
            {installed("") ? <Badge level={1} /> : <small>v1 missing</small>}
            {installed("_v2") ? <Badge level={2} /> : <small>v2 missing</small>}
            <Selector ctx={ctx} />
          </div>
        </div>
        <div className="split">
          <div className="stack">
            <section className="panel stack">
              <h3>
                <Images />
                Generation
              </h3>
              <select
                aria-label="Workflow"
                value={mode}
                onChange={(e) => {
                  setMode(e.target.value);
                  set({
                    ...options,
                    facedetailer_denoise:
                      e.target.value === "stage1"
                        ? 0.22
                        : e.target.value === "stage2"
                          ? 0.28
                          : 0.3,
                  });
                }}
              >
                <option value="portrait">Avatar portrait</option>
                <option value="stage1">Stage 1 · Stock</option>
                <option value="stage2">Stage 2 · Full body</option>
              </select>
              <div className="grid">
                {mode !== "portrait" && input("count", "Count", 1, 24)}
                {input("seed_base", "Seed base", 0, Number.MAX_SAFE_INTEGER)}
                {mode === "stage1" &&
                  input("codeformer_weight", "CodeFormer", 0, 1, 0.01)}

                {input("facedetailer_denoise", "Face denoise", 0, 1, 0.01)}
              </div>
              {mode === "stage1" && (
                <label>
                  <input
                    type="checkbox"
                    checked={options.fix_black}
                    onChange={() =>
                      set({ ...options, fix_black: !options.fix_black })
                    }
                  />
                  Fix black frames
                </label>
              )}
              {mode === "stage2" &&
                ["lora", "secondary"].map((k, i) => (
                  <div className="stack" key={k}>
                    <Input
                      obj={options}
                      k={k}
                      label={i ? "Secondary LoRA" : "Stage 1 LoRA"}
                      options={["", ...loras]}
                      change={() => set({ ...options })}
                    />
                    {input(
                      i ? "secondary_strength" : "strength",
                      "Strength",
                      0,
                      2,
                      0.01,
                    )}
                  </div>
                ))}
              <button disabled={busy} className="primary" onClick={() => run()}>
                <Play />
                Generate
              </button>
              {progress}
              {!!preview && (
                <>
                  <div className="grid">
                    <img
                      src={
                        "/api/characters/" +
                        enc(name) +
                        "/avatar?v=" +
                        ctx.version
                      }
                    />
                    <img src={"/api/" + base + "/portrait?v=" + preview} />
                  </div>
                  <button
                    onClick={async () => {
                      await api("characters/" + enc(name) + "/avatar", "POST");
                      await ctx.refresh();
                      setPreview(0);
                      notify("Avatar synced");
                    }}
                  >
                    Set avatar & sync PNG
                  </button>
                </>
              )}
            </section>
            <section className="panel stack">
              <h3>
                <Combine />
                Training mix
              </h3>
              <div className="between">
                <span>Stage 1 · {count1}</span>
                <span>Stage 2 · {count2}</span>
              </div>
              <progress max={100} value={balance} />
              <small>{balance}% stage 1 · Target 60–70%</small>
              <button
                disabled={busy || !count1 || !count2}
                onClick={async () => {
                  const r = await api(base + "/merge-v2", "POST");
                  show(r.commands);
                  await load();
                  setStage("v2");
                }}
              >
                Merge to v2 & write YAML
              </button>
              {commands && (
                <>
                  <pre>{commands}</pre>
                  <button
                    onClick={() => navigator.clipboard.writeText(commands)}
                  >
                    Copy commands
                  </button>
                </>
              )}
            </section>
          </div>
          <div className="stack">
            <div className="tabs">
              {stages.map((s, i) => (
                <button
                  key={s}
                  className={stage === s ? "active" : ""}
                  onClick={() => setStage(s)}
                >
                  {labels[i]} · {data[s].items.length}
                </button>
              ))}
            </div>
            <div className="between">
              <button disabled={!data[stage].trash} onClick={undo}>
                <Undo2 />
                Undo delete ({data[stage].trash})
              </button>
              <div className="row">
                <ZoomIn />
                <input
                  type="range"
                  aria-label="Zoom"
                  min={105}
                  max={310}
                  value={size}
                  onChange={(e) => zoom(+e.target.value)}
                />
              </div>
            </div>
            <div
              className="gallery"
              style={{
                gridTemplateColumns:
                  "repeat(auto-fill,minmax(" + size + "px,1fr))",
              }}
            >
              {frames.map((f, i) => (
                <button key={f.stem} onClick={() => open(i)}>
                  <img src={src(f) + "&thumb=true"} />
                  <span>{f.filename}</span>
                </button>
              ))}
            </div>
            {!frames.length && (
              <p className="empty">No frames in this stage.</p>
            )}
          </div>
        </div>
      </main>
      {frame && (
        <div className="lightbox">
          <div className="between">
            <div className="row">
              <Images />
              <b>{name}</b> / {labels[stages.indexOf(stage)]} / {frame.filename}
            </div>
            <div className="row">
              {index + 1} of {frames.length}
              <button title="Close" onClick={() => open(-1)}>
                <X />
              </button>
            </div>
          </div>
          <div className="viewer">
            <button title="Previous" onClick={() => move(-1)}>
              <ChevronLeft />
            </button>
            <img src={src(frame)} />
            <button title="Next" onClick={() => move(1)}>
              <ChevronRight />
            </button>
          </div>
          <div className="caption stack">
            <div className="row">
              <textarea
                aria-label="Caption"
                value={caption}
                rows={2}
                onChange={(e) => edit(e.target.value)}
              />
              <button
                onClick={async () => {
                  await api(path + "/caption/" + enc(frame.filename), "PUT", {
                    caption,
                  });
                  await load();
                  notify("Caption saved");
                }}
              >
                <Save />
                Save caption
              </button>
            </div>
            {busy && progress}
            <div className="row center">
              <button
                disabled={moving || busy}
                className="danger"
                onClick={remove}
              >
                <Trash2 />
                Delete <kbd>D</kbd>
              </button>
              <button
                disabled={!data[stage].trash || moving || busy}
                onClick={undo}
              >
                <Undo2 />
                Undo <kbd>Z</kbd>
              </button>
              <button disabled={busy} onClick={() => run(true)}>
                <Dices />
                Re-roll <kbd>R</kbd>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
