import { useState, useEffect, useRef } from "react";
import { Refine } from "./Refine";
import { WandSparkles, ArrowLeft } from "lucide-react";
import {
  Plus,
  Copy,
  Search,
  RefreshCw,
  Braces,
  Save,
  Camera,
  UserRound,
  SlidersHorizontal,
  Shirt,
  ListMusic,
  Waypoints,
  Feather,
  BookOpen,
  CheckCircle2,
  AlertCircle,
  X,
  ScanFace,
  Filter,
  Image as Picture,
} from "lucide-react";
import {
  api,
  Context,
  Row,
  Input,
  Strings,
  Chips,
  Records,
  Pick,
  notify,
  title,
  pretty,
  enc,
  Badge,
} from "./ui";
const tabs = [
  "Visual & LoRA",
  "Pacing",
  "Wardrobe",
  "Repertoire",
  "Story arc",
  "RP prose",
  "Lorebook",
];
const icons = [
  ScanFace,
  SlidersHorizontal,
  Shirt,
  ListMusic,
  Waypoints,
  Feather,
  BookOpen,
];
export function rescale(m: Row[], threshold: number) {
  [0, 30, 65, 100, 125, 155, 190].forEach(
    (x, i) => (m[i].at = Math.round((x * threshold) / 100)),
  );
}
function Roster({ ctx }: { ctx: Context }) {
  const [search, setSearch] = useState(""),
    [tag, setTag] = useState("");
  const [open, setOpen] = useState(false);
  const tags = [...new Set(ctx.people.flatMap((p) => p.tags))];
  async function sync() {
    const result = await api("characters/sync-all", "POST");
    notify(
      Object.keys(result).length
        ? "Could not sync " + pretty(result)
        : "All PNGs synced",
      !!Object.keys(result).length,
    );
  }
  return (
    <aside>
      <div className="between">
        <h3>
          Characters <small>{ctx.people.length}</small>
        </h3>
        <button
          className="icon"
          title="Create blank card"
          onClick={() => create(ctx)}
        >
          <Plus />
        </button>
      </div>
      <div className="search">
        <Search />
        <input
          placeholder="Search roster…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <button title="Filter tags" onClick={() => setOpen(!open)}>
          <Filter />
        </button>
      </div>
      {(open || tag) && (
        <select
          aria-label="Tag filter"
          value={tag}
          onChange={(e) => setTag(e.target.value)}
        >
          <option value="">All tags</option>
          {tags.map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
      )}
      <div className="people">
        {ctx.people
          .filter(
            (p) =>
              (p.name + " " + p.tags.join(" "))
                .toLowerCase()
                .includes(search.toLowerCase()) &&
              (!tag || p.tags.includes(tag)),
          )
          .map((p) => (
            <button
              className={"person " + (ctx.name === p.name ? "chosen" : "")}
              onClick={() => ctx.select(p.name)}
              key={p.name}
            >
              {p.avatar ? (
                <img
                  src={
                    "/api/characters/" +
                    enc(p.name) +
                    "/avatar?thumb=true&v=" +
                    ctx.version
                  }
                />
              ) : (
                <UserRound />
              )}
              <div>
                <div className="between">
                  <strong>{p.name}</strong>
                  {p.score != null && (
                    <small className="gold">
                      {(p.score / 10).toFixed(1)}/10
                    </small>
                  )}
                </div>
                <span className="tags">
                  {p.tags.map((t) => (
                    <span key={t}>{t}</span>
                  ))}
                </span>
                <Badge level={p.lora} />
              </div>
            </button>
          ))}
      </div>
      <div className="stack sidefoot">
        <button onClick={() => create(ctx)}>
          <Plus />
          New character
        </button>
        <button className="flat" onClick={sync}>
          <RefreshCw />
          Sync all PNGs
        </button>
      </div>
    </aside>
  );
}
async function create(ctx: Context, duplicate = "") {
  const name = prompt(
    duplicate ? "Name for duplicate" : "Character name",
  )?.trim();
  if (!name) return;
  await api(
    "characters?name=" + enc(name) + "&duplicate=" + enc(duplicate),
    "POST",
  );
  await ctx.refresh();
  ctx.select(name);
}
export default function Editor({ ctx }: { ctx: Context }) {
  const [card, set] = useState<Row>(),
    [tab, choose] = useState(0),
    [issues, warn] = useState<string[]>([]),
    [raw, setRaw] = useState(false),
    [refining, refine] = useState(false),
    [modified, mark] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const path = "characters/" + enc(ctx.name);
  useEffect(() => {
    if (ctx.name) api(path).then(set);
  }, [path]);
  useEffect(() => {
    if (!card) return;
    let current = true;
    const id = setTimeout(
      () =>
        api<string[]>("lint", "POST", card)
          .then((x) => {
            if (current) warn(x);
          })
          .catch((e) => {
            if (current) warn([e.message]);
          }),
      350,
    );
    return () => {
      clearTimeout(id);
      current = false;
    };
  }, [card]);
  if (!card)
    return (
      <div className="workspace">
        <Roster ctx={ctx} />
        <div className="empty">
          {ctx.name
            ? "Loading…"
            : "Create a character or configure the cards folder in Settings."}
        </div>
      </div>
    );
  const d = card.data,
    e = d.extensions,
    v = e.visual_profile,
    p = e.escalation_profile,
    w = e.wardrobe_profile;
  function change() {
    set({ ...card });
    ctx.dirty(true);
    mark(true);
  }
  function field(
    obj: Row,
    k: string,
    label?: string,
    rows?: number,
    wide = false,
  ) {
    return <Input key={k} {...{ obj, k, change, label, rows, wide }} />;
  }
  function slider(
    obj: Row,
    k: string,
    label: string,
    min = -100,
    max = 100,
    step = 1,
  ) {
    return (
      <Input
        key={k}
        type="range"
        {...{ obj, k, change, label, min, max, step }}
      />
    );
  }
  async function save(sync: boolean) {
    const saved = await api(path, "PUT", card);
    set(saved);
    ctx.dirty(false);
    mark(false);
    await ctx.refresh();
    if (sync) await api(path + "/sync-png", "POST");
    notify(sync ? "Card saved and PNG synced" : "Card saved");
  }
  async function upload(image?: File) {
    if (!image) return;
    const form = new FormData();
    form.append("file", image);
    await api(path + "/avatar", "POST", form);
    await ctx.refresh();
    notify("Avatar updated");
  }
  return (
    <div className="workspace">
      <Roster ctx={ctx} />
      <main className="editor">
        <div className="scroll">
          <div className="sheet">
            <div className="between heading">
              <div>
                <div className="eyebrow">Character editor</div>
                <h1>{v.full_name || ctx.name}</h1>
              </div>
              <div className="row">
                {ctx.returnToBatch && (
                  <button className="chosen" onClick={ctx.backToBatch}>
                    <ArrowLeft />
                    Back to Batch factory
                  </button>
                )}
                <button onClick={() => refine(true)}>
                  <WandSparkles />
                  Local Gemma-4 Refine
                </button>
                <button onClick={() => create(ctx, ctx.name)}>
                  <Copy />
                  Duplicate
                </button>
                <button onClick={() => setRaw(true)}>
                  <Braces />
                  Raw JSON
                </button>
              </div>
            </div>
            <div className="tabs">
              {tabs.map((t, i) => {
                const Icon = icons[i];
                return (
                  <button
                    key={t}
                    className={i === tab ? "active" : ""}
                    onClick={() => choose(i)}
                  >
                    <Icon />
                    {t}
                  </button>
                );
              })}
            </div>
            {tab === 0 && (
              <>
                <div className="visual">
                  <div
                    className="portrait"
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={(e) => {
                      e.preventDefault();
                      upload(e.dataTransfer.files[0]);
                    }}
                  >
                    {ctx.person?.avatar ? (
                      <img src={"/api/" + path + "/avatar?v=" + ctx.version} />
                    ) : (
                      <Picture size={48} />
                    )}
                    <input
                      ref={file}
                      type="file"
                      hidden
                      accept="image/png"
                      onChange={(e) => upload(e.target.files?.[0])}
                    />
                    <button onClick={() => file.current?.click()}>
                      <Camera />
                      Replace avatar
                    </button>
                  </div>
                  <section className="panel stack">
                    <h3>
                      <UserRound />
                      Identity
                    </h3>
                    <div className="grid">
                      {field(v, "full_name")}
                      <Chips obj={v} k="aliases" change={change} />
                      {field(
                        v,
                        "short_ref",
                        "Short reference",
                        undefined,
                        true,
                      )}
                      <Input
                        obj={v}
                        k="style_preset"
                        change={change}
                        options={[
                          "contemporary_cinematic",
                          "editorial",
                          "fantasy",
                          "illustration",
                          "noir",
                        ]}
                      />
                      {field(v, "trigger_word")}
                      <Chips obj={d} k="tags" change={change} />
                      {field(v, "avatar_file", "Avatar filename")}
                    </div>
                  </section>
                </div>
                <section className="panel stack">
                  <h3>
                    <ScanFace />
                    Visual profile
                  </h3>
                  <div className="grid">
                    {field(v, "core_visual", "Core visual", 4)}
                    {field(v, "body_signature", "Body signature", 4)}
                    <Chips obj={v} k="anatomy_flags" change={change} />
                  </div>
                </section>
                <section className="panel stack">
                  <h3>
                    <SlidersHorizontal />
                    LoRA settings
                  </h3>
                  <div className="grid">
                    <Input
                      obj={v}
                      k="lora_name"
                      label="Installed LoRA"
                      options={["", ...ctx.health.comfy.loras]}
                      change={change}
                    />
                    {slider(v, "lora_strength", "LoRA strength", 0, 1, 0.01)}
                    <Strings
                      values={v.lora_training_outfits}
                      label="Training outfits"
                      change={change}
                    />
                  </div>
                </section>
                <Records
                  items={v.trait_overrides}
                  fields={["find", "replace"]}
                  label="Trait overrides"
                  change={change}
                />
              </>
            )}
            {tab === 1 && (
              <>
                <section className="panel stack">
                  <h3>Heat tiers</h3>
                  <div className="grid">
                    <Input
                      obj={p}
                      k="threshold_points"
                      type="number"
                      min={1}
                      change={change}
                    />
                    <button
                      onClick={() => {
                        rescale(p.milestones, p.threshold_points);
                        change();
                      }}
                    >
                      Auto-rescale 7 milestones
                    </button>
                    {field(p, "archetype")}
                    {Object.keys(p.baseline_buckets).map((k) =>
                      slider(
                        p.baseline_buckets,
                        k,
                        (
                          {
                            dynamic: "Yielding ↔ Dominant",
                            warmth: "Intense ↔ Playful",
                            pace: "Sensual ↔ Direct",
                          } as Row
                        )[k] || k,
                      ),
                    )}
                    {field(p, "takeover_style", "Takeover style", 3, true)}
                  </div>
                  {["likes_triggers", "dislikes_triggers"].map((k) => (
                    <Strings
                      key={k}
                      label={title(k)}
                      values={p[k]}
                      change={change}
                    />
                  ))}
                </section>
                <section className="panel stack">
                  {p.milestones.map((m: Row, i: number) => (
                    <div className="milestone" key={i}>
                      <Input obj={m} k="at" type="number" change={change} />
                      {field(m, "label")}
                      {field(m, "unlock_behavior")}
                    </div>
                  ))}
                </section>
              </>
            )}
            {tab === 2 && (
              <>
                <Records
                  items={w.outfits}
                  fields={["top", "bottom", "footwear", "vibe"]}
                  label="Outfits"
                  change={change}
                />
                <Records
                  items={w.lingerie}
                  fields={["bra", "panties"]}
                  label="Lingerie"
                  change={change}
                />
              </>
            )}
            {tab === 3 &&
              p.milestones.map((m: Row, i: number) => (
                <details key={i} className="panel" open={!i}>
                  <summary>{m.label}</summary>
                  <Strings
                    label="Moves"
                    values={(e.tier_actions["tier_" + (i + 1)] ??= [])}
                    change={change}
                  />
                </details>
              ))}
            {tab === 4 &&
              e.story_arc.map((act: Row, i: number) => (
                <section className="panel grid" key={i}>
                  <Input type="number" obj={act} k="act" change={change} />
                  {field(act, "title")}
                  {field(act, "goal", "Goal", 3, true)}
                </section>
              ))}
            {tab === 5 && (
              <section className="panel grid">
                {[
                  "creator_notes",
                  "description",
                  "first_mes",
                  "post_history_instructions",
                ].map((k) => (
                  <div key={k}>
                    {field(d, k, title(k), 9)}
                    <Pick text={d[k]} />
                  </div>
                ))}
                <Strings
                  values={d.alternate_greetings}
                  label="Alternate greetings"
                  change={change}
                  preview
                />
              </section>
            )}
            {tab === 6 && (
              <Records
                items={(d.character_book.entries ??= [])}
                fields={["name"]}
                label="Lorebook"
                change={change}
              >
                {(item) => (
                  <>
                    <label>
                      <input
                        type="checkbox"
                        checked={item.enabled !== false}
                        onChange={(ev) => {
                          item.enabled = ev.target.checked;
                          change();
                        }}
                      />
                      Enabled
                    </label>
                    <Chips obj={item} k="keys" change={change} />
                    {["sticky", "priority", "insertion_order"].map((k) => (
                      <Input
                        key={k}
                        obj={item}
                        k={k}
                        type="number"
                        change={change}
                      />
                    ))}
                    {field(item, "content", "Content", 5, true)}
                  </>
                )}
              </Records>
            )}
          </div>
        </div>
        <footer>
          <div className="row">
            <button
              className={"flat " + (issues.length ? "gold" : "ok")}
              onClick={async () => {
                const list = await api<string[]>("lint", "POST", card);
                warn(list);
                notify(list.join(" · ") || "Lint passed");
              }}
            >
              {issues.length ? <AlertCircle /> : <CheckCircle2 />}
              {issues.length ? issues.length + " warnings" : "Lint passed"}
            </button>
            <span className="muted">
              {modified ? "Unsaved changes" : "All changes saved"}
            </span>
          </div>
          <div className="row">
            <button onClick={() => save(false)}>
              <Save />
              Save JSON
            </button>
            <button className="primary" onClick={() => save(true)}>
              <RefreshCw />
              Save & sync PNG
            </button>
          </div>
        </footer>
        {refining && (
          <Refine
            ctx={ctx}
            card={card}
            roster
            close={() => refine(false)}
            apply={(next) => {
              set(next);
              mark(true);
              ctx.dirty(true);
              refine(false);
            }}
          />
        )}
        {raw && (
          <div className="overlay" onClick={() => setRaw(false)}>
            <section className="drawer" onClick={(e) => e.stopPropagation()}>
              <div className="between">
                <h2>Raw JSON</h2>
                <button onClick={() => setRaw(false)}>
                  <X />
                </button>
              </div>
              <pre>{pretty(card)}</pre>
            </section>
          </div>
        )}
      </main>
    </div>
  );
}
