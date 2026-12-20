import { useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  ChevronDown,
  Clapperboard,
  Compass,
  Download,
  Image,
  LoaderCircle,
  Plus,
  Save,
  Sparkles,
  Trash2,
  Users,
  X,
} from "lucide-react";
import {
  api,
  Chips,
  Context,
  enc,
  Field,
  Input,
  notify,
  Person,
  Provider,
  Row,
  Strings,
  useLoad,
} from "./ui";
import "./campaigns.css";

type Story = Row & {
  roles: Row[];
  chapters: Row[];
  pair_dynamics: Row[];
  world_lore: Row[];
};
type EditorProps = { story: Story; change: () => void };
const path = (story: Row) => "campaigns/" + enc(story.id);
const cover = (story: Row) =>
  "/api/" + path(story) + "/cover?v=" + enc(story.updated);

function Lore({
  label,
  items,
  change,
}: {
  label: string;
  items: Row[];
  change: () => void;
}) {
  return (
    <section className="panel stack">
      <div className="between">
        <h3>
          <BookOpen />
          {label}
        </h3>
        <button
          onClick={() => {
            items.push({
              id: crypto.randomUUID(),
              name: "",
              keys: [],
              content: "",
            });
            change();
          }}
        >
          <Plus />
          Add lore
        </button>
      </div>
      {items.map((item, i) => (
        <div className="subpanel stack" key={item.id}>
          <div className="grid">
            <Input obj={item} k="name" change={change} />
            <Chips obj={item} k="keys" label="Keywords" change={change} />
          </div>
          <Input obj={item} k="content" rows={3} change={change} />
          <button
            className="flat danger"
            onClick={() => {
              items.splice(i, 1);
              change();
            }}
          >
            <Trash2 />
            Remove lore
          </button>
        </div>
      ))}
    </section>
  );
}

function Overview({
  story,
  change,
  render,
}: EditorProps & { render: () => void }) {
  return (
    <>
      <div className="visual">
        <section className="panel stack">
          <div className="portrait">
            {story.cover_file ? (
              <img src={cover(story)} alt="Campaign cover" />
            ) : (
              <div className="stack empty-cover">
                <Clapperboard />
                No cover yet
              </div>
            )}
          </div>
          <Input obj={story} k="cover_prompt" rows={3} change={change} />
          <button disabled={!story.cover_prompt.trim()} onClick={render}>
            <Image />
            Generate cover
          </button>
        </section>
        <section className="panel stack">
          <Input obj={story} k="title" change={change} />
          <div className="grid">
            <Input obj={story} k="genre" change={change} />
            <Input obj={story} k="tone" change={change} />
          </div>
          <Input obj={story} k="premise" rows={5} change={change} />
          <Input obj={story} k="director_rules" rows={5} change={change} />
        </section>
      </div>
      <Lore label="World lore" items={story.world_lore} change={change} />
    </>
  );
}

function Chapters({ story, change }: EditorProps) {
  const [index, select] = useState(0);
  const { roles, chapters } = story;
  const chapter = chapters[index];
  function update(next: number) {
    chapters.forEach((c, i) => (c.number = i + 1));
    for (const role of roles) {
      const first = chapters.find((c) => c.active_roles.includes(role.id));
      role.entry_chapter =
        first?.number ?? Math.min(role.entry_chapter, chapters.length);
    }
    select(next);
    change();
  }
  function move(by: number) {
    chapters.splice(index + by, 0, ...chapters.splice(index, 1));
    update(index + by);
  }
  return (
    <>
      <div className="chapter-strip">
        {chapters.map((c, i) => (
          <button
            key={c.id}
            className={i === index ? "chosen" : ""}
            onClick={() => select(i)}
          >
            <small>Chapter {i + 1}</small>
            <b>{c.title}</b>
          </button>
        ))}
        {chapters.length < 6 && (
          <button
            onClick={() => {
              chapters.push({
                id: crypto.randomUUID(),
                title: "New chapter",
                location: "",
                active_roles: roles.map((r) => r.id),
                objective: "",
                beats: [],
                exit_condition: "",
                heat_policy: "steady",
                chapter_lore: [],
                opening_scene: "",
              });
              update(chapters.length - 1);
            }}
          >
            <Plus />
            Add chapter
          </button>
        )}
      </div>
      {chapter && (
        <>
          <section className="panel stack">
            <div className="between">
              <h3>Chapter {index + 1}</h3>
              <div className="row">
                <button disabled={!index} onClick={() => move(-1)}>
                  <ArrowLeft />
                  Earlier
                </button>
                <button
                  disabled={index === chapters.length - 1}
                  onClick={() => move(1)}
                >
                  Later
                  <ArrowRight />
                </button>
                <button
                  className="icon danger"
                  title="Remove chapter"
                  disabled={chapters.length <= 3}
                  onClick={() => {
                    if (confirm("Remove chapter and its lore?")) {
                      chapters.splice(index, 1);
                      update(Math.max(0, index - 1));
                    }
                  }}
                >
                  <Trash2 />
                </button>
              </div>
            </div>
            <div className="grid">
              <Input obj={chapter} k="title" change={change} />
              <Input obj={chapter} k="location" change={change} />
            </div>
            <Field label="Active roles">
              <div className="row">
                {roles.map((role) => (
                  <label key={role.id}>
                    <input
                      type="checkbox"
                      checked={chapter.active_roles.includes(role.id)}
                      onChange={(e) => {
                        chapter.active_roles = e.target.checked
                          ? [...chapter.active_roles, role.id]
                          : chapter.active_roles.filter(
                              (id: string) => id !== role.id,
                            );
                        update(index);
                      }}
                    />
                    {role.title}
                    {role.cast_character && " · " + role.cast_character}
                  </label>
                ))}
              </div>
            </Field>
            <Input obj={chapter} k="objective" rows={2} change={change} />
            <Strings label="Beats" values={chapter.beats} change={change} />
            <Input obj={chapter} k="exit_condition" rows={2} change={change} />
            <Input
              obj={chapter}
              k="heat_policy"
              options={["slow_burn", "steady", "high_stakes"]}
              change={change}
            />
            {index === 0 && (
              <Input obj={chapter} k="opening_scene" rows={8} change={change} />
            )}
          </section>
          <Lore
            label="Chapter lore"
            items={chapter.chapter_lore}
            change={change}
          />
        </>
      )}
    </>
  );
}

function Portrait({ person }: { person?: Person }) {
  return (
    <>
      {person?.avatar ? <img alt="" src={person.avatar} /> : <Users />}
      <span>
        <b>{person?.name || "Choose character"}</b>
        {person && (
          <small>
            {[person.archetype, ...person.tags].filter(Boolean).join(" · ")}
          </small>
        )}
      </span>
    </>
  );
}

function Picker({
  people,
  role,
  change,
}: {
  people: Person[];
  role: Row;
  change: () => void;
}) {
  const [open, toggle] = useState(false);
  function pick(name: string | null) {
    if (name !== role.cast_character) {
      role.cast_character = name;
      role.tie_in_hook = "";
      change();
    }
    toggle(false);
  }
  return (
    <div
      className="campaign-picker"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) toggle(false);
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") toggle(false);
      }}
    >
      <button aria-expanded={open} onClick={() => toggle(!open)}>
        <Portrait person={people.find((p) => p.name === role.cast_character)} />
        <ChevronDown />
      </button>
      {open && (
        <div>
          {people.map((p) => (
            <button key={p.name} onClick={() => pick(p.name)}>
              <Portrait person={p} />
            </button>
          ))}
          <button onClick={() => pick(null)}>Clear assignment</button>
        </div>
      )}
    </div>
  );
}

function CastingBoard({
  story,
  change,
  ctx,
  integrate,
  refine,
  ready,
}: EditorProps & {
  ctx: Context;
  integrate: () => void;
  refine: () => void;
  ready: boolean;
}) {
  const { roles, chapters, pair_dynamics: pairs } = story;
  const catalog = useLoad<Row>(
    ctx.health.paths.wardrobe_catalog_path ? "wardrobe-catalog" : "",
  );
  function remove(role: Row) {
    if (!confirm("Remove this role and its pair dynamics?")) return;
    story.roles = roles.filter((r) => r !== role);
    story.pair_dynamics = pairs.filter(
      (p) => p.role_a !== role.id && p.role_b !== role.id,
    );
    for (const c of chapters)
      c.active_roles = c.active_roles.filter((id: string) => id !== role.id);
    change();
  }
  return (
    <>
      <div className="between">
        <button
          disabled={roles.length >= 5}
          onClick={() => {
            const id = crypto.randomUUID();
            roles.push({
              id,
              title: "New role",
              entry_chapter: 1,
              cast_character: null,
              wardrobe_collection_id: null,
              tie_in_hook: "",
            });
            chapters.forEach((c) => c.active_roles.push(id));
            change();
          }}
        >
          <Plus />
          Add role
        </button>
        <div className="row">
          <button disabled={!ready} onClick={integrate}>
            <Sparkles />
            Generate cast tie-ins &amp; opening
          </button>
          <button disabled={!ready} onClick={refine}>
            Local Gemma-4 Refine
          </button>
        </div>
      </div>
      <div className="campaign-roles">
        {roles.map((role, i) => (
          <section className="panel stack" key={role.id}>
            <div className="between">
              <h3>Role {i + 1}</h3>
              <button
                className="icon danger"
                title="Remove role"
                disabled={roles.length <= 2}
                onClick={() => remove(role)}
              >
                <Trash2 />
              </button>
            </div>
            <Picker people={ctx.people} role={role} change={change} />
            {role.cast_character &&
              roles.some(
                (r) => r !== role && r.cast_character === role.cast_character,
              ) && <small className="gold">Also cast in another role</small>}
            <Input obj={role} k="title" label="Role title" change={change} />
            <Input obj={role} k="archetype_hint" change={change} />
            <Input obj={role} k="story_function" change={change} rows={3} />
            <Field label="Entry chapter">
              <select
                aria-label="Entry chapter"
                value={role.entry_chapter}
                onChange={(e) => {
                  role.entry_chapter = Number(e.target.value);
                  for (const c of chapters) {
                    if (c.number <= role.entry_chapter)
                      c.active_roles = c.active_roles.filter(
                        (id: string) => id !== role.id,
                      );
                    if (c.number === role.entry_chapter)
                      c.active_roles.push(role.id);
                  }
                  change();
                }}
              >
                {chapters.map((c) => (
                  <option key={c.id} value={c.number}>
                    {c.number} · {c.title}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Wardrobe collection">
              <select
                aria-label="Wardrobe collection"
                value={role.wardrobe_collection_id ?? ""}
                onChange={(e) => {
                  role.wardrobe_collection_id = Number(e.target.value) || null;
                  change();
                }}
              >
                <option value="">Character default</option>
                {catalog?.collections.map((c: Row) => (
                  <option key={c.id} value={c.id}>
                    {c.number} · {c.name}
                  </option>
                ))}
              </select>
            </Field>
            <Input
              obj={role}
              k="tie_in_hook"
              label="Tie-in hook"
              rows={4}
              change={change}
            />
          </section>
        ))}
      </div>
      <section className="panel stack">
        <div className="between">
          <h3>Pair dynamics</h3>
          <button
            disabled={roles.length < 2}
            onClick={() => {
              pairs.push({
                id: crypto.randomUUID(),
                role_a: roles[0].id,
                role_b: roles[1].id,
                label: "",
                tension: "",
              });
              change();
            }}
          >
            <Plus />
            Add pair
          </button>
        </div>
        {pairs.map((pair, i) => (
          <div key={pair.id} className="subpanel stack">
            <div className="row">
              {["role_a", "role_b"].map((key, j) => (
                <select
                  aria-label={j ? "Role B" : "Role A"}
                  key={key}
                  value={pair[key]}
                  onChange={(e) => {
                    pair[key] = e.target.value;
                    change();
                  }}
                >
                  {roles.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.cast_character || r.title}
                    </option>
                  ))}
                </select>
              ))}
              <input
                aria-label="Pair label"
                placeholder="Dynamic label"
                value={pair.label}
                onChange={(e) => {
                  pair.label = e.target.value;
                  change();
                }}
              />
              <button
                title="Remove pair"
                className="icon danger"
                onClick={() => {
                  pairs.splice(i, 1);
                  change();
                }}
              >
                <Trash2 />
              </button>
            </div>
            <Input obj={pair} k="tension" rows={2} change={change} />
          </div>
        ))}
      </section>
      {chapters.length > 0 && (
        <section className="panel">
          <Input
            obj={chapters[0]}
            k="opening_scene"
            rows={6}
            label="Chapter 1 opening scene"
            change={change}
          />
        </section>
      )}
    </>
  );
}

function Review({
  diff,
  close,
  apply,
}: {
  diff: Row;
  close: () => void;
  apply: () => void;
}) {
  const { before, after } = diff;
  function compare(label: string, previous: string, next: string) {
    if (previous === next) return null;
    return (
      <div className="stack" key={label}>
        <b>{label}</b>
        <div className="grid diff">
          <div>
            <small>Before</small>
            <pre>{previous}</pre>
          </div>
          <div>
            <small className="ok">After</small>
            <pre>{next}</pre>
          </div>
        </div>
      </div>
    );
  }
  return (
    <div className="overlay modal">
      <section
        className="review panel stack"
        role="dialog"
        aria-label="Review refinement"
      >
        <div className="between">
          <h3>Review refinement</h3>
          <button className="icon" onClick={close}>
            <X />
          </button>
        </div>
        {compare(
          "Opening scene",
          before.chapters[0].opening_scene,
          after.chapters[0].opening_scene,
        )}
        {after.chapters.map((c: Row, i: number) =>
          compare(
            "Chapter " + c.number + " beats",
            before.chapters[i].beats.join("\n"),
            c.beats.join("\n"),
          ),
        )}
        {after.roles.map((r: Row, i: number) =>
          compare(
            "Role " + (i + 1) + " · " + r.title,
            before.roles[i].tie_in_hook,
            r.tie_in_hook,
          ),
        )}
        {after.pair_dynamics.map((p: Row, i: number) =>
          compare(
            "Pair " + (i + 1) + " · " + p.label,
            before.pair_dynamics[i].tension,
            p.tension,
          ),
        )}
        <div className="between">
          <button onClick={close}>Discard</button>
          <button className="primary" onClick={apply}>
            Apply changes
          </button>
        </div>
      </section>
    </div>
  );
}

function ExportPreview({ result }: { result: Row }) {
  return (
    <details className="campaign-preview" open>
      <summary>
        Compiled preview · {result.lore_entry_count} World Info entries
      </summary>
      <div className="stack">
        {result.warnings.map((w: string) => (
          <small className="gold" key={w}>
            {w}
          </small>
        ))}
        <code>
          {[
            result.card_json_path,
            result.card_png_path,
            result.world_json_path,
          ].join("\n")}
        </code>
        <p>{result.description}</p>
      </div>
    </details>
  );
}

export default function Campaigns({ ctx }: { ctx: Context }) {
  const [version, refresh] = useState(0);
  const list = useLoad<Row[]>("campaigns", version);
  const [story, setStory] = useState<Story>();
  const [tab, select] = useState("Overview");
  const [busy, wait] = useState("");
  const [diff, review] = useState<Row>();
  const [result, preview] = useState<Row>();
  const [brief, setBrief] = useState<Row>({
    concept_brief: "",
    genre: "Mystery",
    chapter_count: 3,
    role_count: 3,
    provider_id: ctx.cfg.routing.drafter_pass_1_3_provider_id,
  });
  const cast = story?.roles.map((r) => r.cast_character).filter(Boolean) ?? [];
  const ready = new Set(cast).size >= 2 && !!story?.chapters.length;
  function change() {
    if (story) setStory({ ...story });
    ctx.dirty(true);
    preview(undefined);
  }
  function load(next?: Story) {
    setStory(next);
    ctx.dirty(!!next && !next.id);
    preview(undefined);
    select("Overview");
  }
  async function run(label: string, job: () => Promise<void>) {
    wait(label);
    try {
      await job();
    } catch (error) {
      notify((error as Error).message, true);
    } finally {
      wait("");
    }
  }
  function saved(next: Story) {
    setStory(next);
    ctx.dirty(false);
    refresh((v) => v + 1);
  }
  async function persist(current: Story) {
    if (current.id && !ctx.isDirty) return current;
    const next = await api<Story>(
      current.id ? path(current) : "campaigns",
      current.id ? "PUT" : "POST",
      current,
    );
    saved(next);
    return next;
  }
  function action(label: string, route: string) {
    if (!story) return;
    run(label, async () => {
      const current = await persist(story);
      const url = path(current) + "/" + route;
      if (route === "refine") review(await api(url, "POST"));
      else if (route === "compile") {
        const exported = await api(url, "POST");
        saved({
          ...current,
          last_compiled: exported.last_compiled,
          updated: exported.last_compiled,
        });
        preview(exported);
      } else {
        const provider =
          route === "cast/integrate"
            ? "?provider_id=" + enc(brief.provider_id)
            : "";
        saved(await api<Story>(url + provider, "POST"));
        preview(undefined);
        notify(
          route === "cover" ? "Cover ready" : "Cast tie-ins and opening saved",
        );
      }
    });
  }
  function remove(current: Story) {
    if (!confirm("Delete " + current.title + " from Campaigns?")) return;
    const exports = confirm(
      "Also remove the exported SillyTavern card and World Info? Cancel to keep them.",
    );
    run("Deleting campaign", async () => {
      await api(path(current) + "?remove_exports=" + exports, "DELETE");
      refresh((v) => v + 1);
      load();
    });
  }
  function draft() {
    run("Drafting storyline", async () => {
      const next = await api<Story>("campaigns/draft/outline", "POST", brief);
      load(next);
    });
  }
  return (
    <div className="workspace campaigns">
      <aside>
        <h3>
          <Compass />
          Campaigns
        </h3>
        <button
          onClick={() => {
            if (ctx.leave()) {
              load();
              setBrief({ ...brief, concept_brief: "" });
            }
          }}
        >
          <Plus />
          New campaign
        </button>
        {list?.map((item) => (
          <button
            key={item.id}
            className={
              "campaign-link " + (story?.id === item.id ? "chosen" : "flat")
            }
            onClick={() => {
              if (ctx.leave())
                run("Loading campaign", async () =>
                  load(await api<Story>(path(item))),
                );
            }}
          >
            {item.cover_file ? (
              <img alt="" src={cover(item)} />
            ) : (
              <Clapperboard />
            )}
            <span>
              <b>{item.title}</b>
              <small>
                {item.cast_count} cast · {item.chapter_count} chapters
              </small>
              {item.compiled && <small className="badge l2">Compiled</small>}
            </span>
          </button>
        ))}
      </aside>
      {!story ? (
        <main className="scroll">
          <div className="sheet campaign-start">
            <div>
              <p className="eyebrow">New campaign</p>
              <h1>Draft a storyline</h1>
            </div>
            <section className="panel stack">
              <Field label="Concept brief">
                <textarea
                  aria-label="Concept brief"
                  rows={6}
                  value={brief.concept_brief}
                  placeholder="A lighthouse goes dark on the eve of a regatta. Each guest has a different story about the missing keeper…"
                  onChange={(e) => {
                    setBrief({ ...brief, concept_brief: e.target.value });
                    ctx.dirty(!!e.target.value);
                  }}
                />
              </Field>
              <div className="grid">
                <Input
                  obj={brief}
                  k="genre"
                  change={() => setBrief({ ...brief })}
                />
                <Provider
                  cfg={ctx.cfg}
                  label="Story provider"
                  value={brief.provider_id}
                  onChange={(provider_id) =>
                    setBrief({ ...brief, provider_id })
                  }
                />
                {["chapter_count", "role_count"].map((key, i) => (
                  <Field label={i ? "Role slots" : "Chapters"} key={key}>
                    <select
                      aria-label={i ? "Role count" : "Chapter count"}
                      value={brief[key]}
                      onChange={(e) =>
                        setBrief({ ...brief, [key]: Number(e.target.value) })
                      }
                    >
                      {(i ? [2, 3, 4, 5] : [3, 4, 5, 6]).map((n) => (
                        <option key={n}>{n}</option>
                      ))}
                    </select>
                  </Field>
                ))}
              </div>
              <div className="between">
                <small>Assign roster characters after drafting.</small>
                <button
                  className="primary"
                  disabled={!brief.concept_brief.trim()}
                  onClick={draft}
                >
                  <Sparkles />
                  Draft storyline
                </button>
              </div>
            </section>
          </div>
        </main>
      ) : (
        <main className="editor">
          <div className="campaign-head stack">
            <div className="between">
              <h2>{story.title || "Untitled campaign"}</h2>
              <div className="row">
                {story.id && (
                  <button
                    className="icon danger"
                    title="Delete campaign"
                    onClick={() => remove(story)}
                  >
                    <Trash2 />
                  </button>
                )}
                <button
                  disabled={!ctx.isDirty}
                  onClick={() =>
                    run("Saving campaign", async () => {
                      await persist(story);
                      notify("Campaign saved");
                    })
                  }
                >
                  <Save />
                  Save campaign
                </button>
              </div>
            </div>
            <div className="tabs">
              {["Overview", "Chapters", "Casting board"].map((label) => (
                <button
                  key={label}
                  className={label === tab ? "active" : ""}
                  onClick={() => select(label)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
          <div className="scroll" key={tab + story.id}>
            <div className="sheet">
              {tab === "Overview" && (
                <Overview
                  story={story}
                  change={change}
                  render={() => action("Generating cover", "cover")}
                />
              )}
              {tab === "Chapters" && <Chapters story={story} change={change} />}
              {tab === "Casting board" && (
                <CastingBoard
                  story={story}
                  change={change}
                  ctx={ctx}
                  ready={ready}
                  integrate={() =>
                    action("Writing cast tie-ins and opening", "cast/integrate")
                  }
                  refine={() => action("Refining campaign", "refine")}
                />
              )}
            </div>
          </div>
          {result && (
            <ExportPreview result={result} key={result.last_compiled} />
          )}
          <footer>
            <small className={ready ? "ok" : ""}>
              {cast.length}/{story.roles.length} roles cast ·{" "}
              {story.chapters.length} chapters ·{" "}
              {story.cover_file ? "Cover ready" : "Placeholder cover"}
            </small>
            <button
              disabled={!ready}
              className="primary"
              onClick={() => action("Exporting campaign", "compile")}
            >
              <Download />
              Compile &amp; export to SillyTavern
            </button>
          </footer>
        </main>
      )}
      {busy && (
        <div className="overlay modal" role="status">
          <h3>
            <LoaderCircle className="spin" />
            {busy}…
          </h3>
        </div>
      )}
      {diff && (
        <Review
          diff={diff}
          close={() => review(undefined)}
          apply={() => {
            setStory(diff.after);
            ctx.dirty(true);
            preview(undefined);
            review(undefined);
          }}
        />
      )}
    </div>
  );
}
