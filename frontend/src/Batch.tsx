import { useEffect, useState } from "react";
import {
  BookOpenCheck,
  Check,
  Dices,
  Layers,
  Settings2,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import { Context, Provider, Row, api, notify, useLoad } from "./ui";
import { Preset, presets as defaultPresets } from "./Refine";
import { dimensions } from "./Providers";
import { scripts as personas } from "./Evaluation";
import { Catalog, toggle } from "./WardrobeCatalog";
import { Workbench } from "./Workbench";

const placeholders: Record<string, string> = {
  genre_setting: "e.g. contemporary loft, noir lounge…",
  age_bracket: "e.g. 19–22, early 20s, mid-30s…",
  visual_palette: "e.g. auburn, red, blonde…",
  occupation_context: "e.g. tattoo apprentice, bartender…",
  core_motivation: "e.g. thrill-seeker, quid pro quo…",
  personality_contrast: "e.g. bratty teasing, cool poise…",
};

export function Batch({ ctx }: { ctx: Context }) {
  const pools = useLoad<Record<string, string[]>>("drafter/concept-pools");
  const loadedPresets = useLoad<Preset[]>("drafter/presets");
  const presets = loadedPresets || defaultPresets;
  const [pins, setPins] = useState<Record<string, string[]>>({});
  const [draftInputs, setDraftInputs] = useState<Record<string, string>>({});
  const [twist, setTwist] = useState("");
  const [count, setCount] = useState(3);
  const [pass13, setPass13] = useState(
    ctx.cfg.routing.drafter_pass_1_3_provider_id,
  );
  const [pass4, setPass4] = useState(
    ctx.cfg.routing.drafter_pass_4_provider_id,
  );
  const [selectedPresets, setSelectedPresets] = useState<string[]>(
    defaultPresets.map((p) => p.id),
  );
  useEffect(() => {
    if (loadedPresets?.length) {
      setSelectedPresets(loadedPresets.map((p) => p.id));
    }
  }, [loadedPresets]);
  const [chipMode, setChipMode] = useState<"base_plus_random" | "all">(
    "base_plus_random",
  );
  const [customNote, setCustomNote] = useState("");
  const [useTaste, setUseTaste] = useState(true);
  const [catalogMode, setCatalogMode] = useState(false);
  const catalog = useLoad<Catalog>(catalogMode ? "wardrobe-catalog" : "");
  const [categories, setCategories] = useState<string[]>([]);
  const [collectionIds, setCollectionIds] = useState<number[]>([]);
  const [outfits, setOutfits] = useState(5);
  const [lingerie, setLingerie] = useState(5);
  const [faces, setFaces] = useState(3);
  const [looks, setLooks] = useState(3);
  const [timing, setTiming] = useState("during_batch");
  const [runPortrait, setRunPortrait] = useState(true);
  const [runGrader, setRunGrader] = useState(true);
  const [turns, setTurns] = useState(8);
  const [persona, setPersona] = useState(Object.values(personas)[0]);

  const [review, setReview] = useState(!!ctx.batch.id);
  const [job, setJob] = useState<Row>();
  const [starting, setStarting] = useState(false);
  const [stopping, setStopping] = useState(false);
  const busy = starting || !!job;
  const { refreshRoster, selectBatch } = ctx;

  useEffect(() => {
    let mounted = true;
    api("drafter/batch/latest").then(({ active_job, latest }) => {
      if (!mounted) return;
      if (active_job) {
        setJob(active_job);
        if (!ctx.batch.id) {
          selectBatch({ id: active_job.job_id, character: "" });
          setReview(true);
        }
      }
      if (latest) refreshRoster();
    });
    return () => {
      mounted = false;
    };
  }, []);

  const jobId: string | undefined = job?.job_id;
  useEffect(() => {
    if (!jobId) return;
    let mounted = true;
    let timer = 0;
    let seen = 0;
    async function poll() {
      try {
        const result = await api("jobs/" + jobId);
        if (!mounted) return;
        const done = ["completed", "failed"].includes(result.status);
        const count = result.items?.length ?? 0;
        if (done || seen !== count) {
          seen = count;
          refreshRoster();
        }
        if (done) {
          setJob(undefined);
          setStopping(false);
          if (result.error) notify(result.error, true);
          else {
            const saved = result.items.filter(
              (i: Row) => i.status === "completed" || i.saved,
            ).length;
            notify(
              `Batch ${result.result.cancelled ? "stopped" : "complete"} · ${saved} of ${result.requested} saved`,
            );
          }
          return;
        }
        setJob(result);
        timer = window.setTimeout(poll, ctx.cfg.mock ? 65 : 1200);
      } catch (err) {
        if (mounted) {
          setJob(undefined);
          setStopping(false);
          notify((err as Error).message, true);
        }
      }
    }
    poll();
    return () => {
      mounted = false;
      window.clearTimeout(timer);
    };
  }, [jobId, ctx.cfg.mock, refreshRoster]);

  function addPinValues(dim: string, raw: string) {
    const parts = raw
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (!parts.length) return;
    setPins((cur) => {
      const existing = cur[dim] || [];
      const next = [...existing];
      for (const p of parts) {
        if (!next.some((x) => x.toLowerCase() === p.toLowerCase())) {
          next.push(p);
        }
      }
      return { ...cur, [dim]: next };
    });
  }

  function removePinValue(dim: string, value: string) {
    setPins((cur) => {
      const next = (cur[dim] || []).filter((v) => v !== value);
      if (!next.length) {
        const copy = { ...cur };
        delete copy[dim];
        return copy;
      }
      return { ...cur, [dim]: next };
    });
  }

  const activePinCount = Object.values(pins).reduce(
    (sum, list) => sum + list.length,
    0,
  );

  async function startBatch() {
    // Commit any uncommitted text sitting in a pin input box before starting
    const finalPins: Record<string, string[]> = {};
    for (const dim of Object.keys(dimensions)) {
      const list = [...(pins[dim] || [])];
      const pending = (draftInputs[dim] || "")
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      for (const p of pending) {
        if (!list.some((x) => x.toLowerCase() === p.toLowerCase())) {
          list.push(p);
        }
      }
      if (list.length) finalPins[dim] = list;
    }
    if (Object.values(draftInputs).some((v) => v.trim())) {
      setPins(finalPins);
      setDraftInputs({});
    }

    setStarting(true);
    try {
      const { job_id } = await api("drafter/batch", "POST", {
        count,
        pins: finalPins,
        custom_twist: twist,
        preset_ids: selectedPresets,
        chip_mode: chipMode,
        custom_note: customNote,
        use_taste_rules: useTaste,
        pass_1_3_provider_id: pass13,
        pass_4_provider_id: pass4,
        wardrobe_source: catalogMode ? "catalog" : "llm",
        wardrobe_collection_ids: collectionIds,
        wardrobe_categories: categories,
        wardrobe_outfit_count: outfits,
        wardrobe_lingerie_count: lingerie,
        face_count: faces,
        outfit_preview_count: looks,
        outfit_preview_mode: timing,
        run_portrait: runPortrait,
        run_grader: runGrader,
        grader_turns: turns,
        grader_persona: persona,
      });
      setJob({ job_id, requested: count, position: 1, logs: [], items: [] });
      selectBatch({ id: job_id, character: "" });
      setReview(true);
    } finally {
      setStarting(false);
    }
  }

  async function stopBatch() {
    if (!job?.job_id) return;
    setStopping(true);
    try {
      await api("jobs/" + job.job_id + "/cancel", "POST");
      notify("Will stop after the current character finishes");
    } catch (err) {
      setStopping(false);
      throw err;
    }
  }

  function togglePreset(id: string) {
    setSelectedPresets((cur) =>
      cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id],
    );
  }

  const batchLooks =
    timing === "during_batch" ? Math.min(looks, catalogMode ? outfits : 6) : 0;
  const estMinPerChar =
    4.2 +
    (runPortrait ? faces * 0.7 + batchLooks * 0.9 : 0) +
    (runGrader ? turns * 0.125 : 0);
  const estTotalMin = Math.round(count * estMinPerChar);

  function showLive() {
    if (jobId && ctx.leave()) {
      selectBatch({ id: jobId, character: "" });
      setReview(true);
    }
  }

  return (
    <>
      <div className="between batch-toolbar">
        <div className="tabs">
          <button
            className={!review ? "active" : ""}
            onClick={() => {
              if (review && ctx.leave()) setReview(false);
            }}
          >
            <Settings2 /> Configure & run
          </button>
          <button
            className={review ? "active" : ""}
            onClick={() => setReview(true)}
          >
            <BookOpenCheck /> Review workbench
          </button>
        </div>
        {job ? (
          <div className="row wrap">
            {(!review || ctx.batch.id !== jobId) && (
              <button className="chosen" onClick={showLive}>
                View live · {job.position ?? 1}/{job.requested}
              </button>
            )}
            <button
              className="danger"
              disabled={stopping || job.cancel}
              onClick={stopBatch}
            >
              <Square />{" "}
              {stopping || job.cancel
                ? "Stopping after current…"
                : "Stop after current"}
            </button>
          </div>
        ) : (
          !review && (
            <div className="row wrap launch">
              <label>
                Characters
                <input
                  aria-label="Characters to generate (1–20)"
                  type="number"
                  min={1}
                  max={20}
                  value={count}
                  onChange={(e) =>
                    setCount(
                      Math.max(
                        1,
                        Math.min(20, Math.floor(Number(e.target.value)) || 1),
                      ),
                    )
                  }
                />
              </label>
              <small>~{estTotalMin} min</small>
              <button
                className="primary"
                disabled={
                  busy ||
                  !loadedPresets ||
                  (catalogMode && !catalog?.collections.length)
                }
                onClick={startBatch}
              >
                <Sparkles />{" "}
                {starting
                  ? "Starting…"
                  : `Batch generate ${count} character${count === 1 ? "" : "s"}`}
              </button>
            </div>
          )
        )}
      </div>
      {review ? (
        <Workbench ctx={ctx} job={job} setup={() => setReview(false)} />
      ) : (
        <div className="batch-setup">
          <section className="panel stack">
            <div className="between">
              <h3>
                <Dices />
                Batch trait constraints <small>(optional)</small>
              </h3>
              {activePinCount > 0 && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setPins({});
                    setDraftInputs({});
                  }}
                >
                  Clear all pins ({activePinCount})
                </button>
              )}
            </div>
            <small>
              Leave a trait empty for a random roll. Pin one value for everyone
              or enter several separated by commas to cycle through them evenly.
            </small>
            <fieldset disabled={busy} className="stack">
              <div className="slots">
                {Object.entries(dimensions).map(([dim, label]) => {
                  const list = pins[dim] || [];
                  const poolOptions = pools?.[dim] || [];
                  const statusText =
                    list.length === 0
                      ? "Random per character"
                      : list.length === 1
                        ? "Pinned for all"
                        : `Cycles ${list.length} choices`;
                  return (
                    <section
                      key={dim}
                      className={
                        "subpanel stack " + (list.length ? "pinned" : "")
                      }
                    >
                      <div className="between">
                        <b>{label}</b>
                        <small className={list.length ? "gold" : "muted"}>
                          {statusText}
                        </small>
                      </div>
                      <div className="chips">
                        {list.map((val) => (
                          <button
                            key={val}
                            type="button"
                            title="Remove pin"
                            onClick={() => removePinValue(dim, val)}
                          >
                            {val}
                            <X size={12} />
                          </button>
                        ))}
                        <input
                          aria-label={label + " pins"}
                          value={draftInputs[dim] || ""}
                          placeholder={
                            list.length ? "+ Add" : placeholders[dim]
                          }
                          onChange={(e) =>
                            setDraftInputs((cur) => ({
                              ...cur,
                              [dim]: e.target.value,
                            }))
                          }
                          onBlur={() => {
                            if ((draftInputs[dim] || "").trim()) {
                              addPinValues(dim, draftInputs[dim]);
                              setDraftInputs((cur) => ({ ...cur, [dim]: "" }));
                            }
                          }}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") {
                              e.preventDefault();
                              addPinValues(dim, draftInputs[dim] || "");
                              setDraftInputs((cur) => ({ ...cur, [dim]: "" }));
                            }
                          }}
                        />
                      </div>
                      {poolOptions.length > 0 && (
                        <select
                          aria-label={"Pick " + label + " from pool"}
                          className="poolpick"
                          value=""
                          onChange={(e) => {
                            if (e.target.value)
                              addPinValues(dim, e.target.value);
                          }}
                        >
                          <option value="">+ Pick from saved pool…</option>
                          {poolOptions
                            .filter((opt) => !list.includes(opt))
                            .map((opt) => (
                              <option key={opt} value={opt}>
                                {opt}
                              </option>
                            ))}
                        </select>
                      )}
                    </section>
                  );
                })}
              </div>
              <label>
                Optional twist / guardrail (applies across batch)
                <textarea
                  rows={2}
                  placeholder="Optional recurring theme, dynamic, or guardrail shared across every rolled character…"
                  value={twist}
                  onChange={(e) => setTwist(e.target.value)}
                />
              </label>
            </fieldset>
          </section>

          <section className="panel stack">
            <div className="between">
              <h3>
                <Layers />
                Batch pipeline settings
              </h3>
              <small>~{estMinPerChar.toFixed(1)} min per character</small>
            </div>
            <fieldset disabled={busy} className="stack">
              <div className="grid">
                <Provider
                  cfg={ctx.cfg}
                  label="Pass 1–3 provider"
                  value={pass13}
                  onChange={setPass13}
                />
                <Provider
                  cfg={ctx.cfg}
                  label="Pass 4 provider"
                  value={pass4}
                  onChange={setPass4}
                />
              </div>
              <div className="field">
                <span>Pass 4 chip mode</span>
                <div className="row wrap">
                  <button
                    type="button"
                    className={chipMode === "base_plus_random" ? "chosen" : ""}
                    onClick={() => setChipMode("base_plus_random")}
                  >
                    Overhaul + 1 random flavor
                  </button>
                  <button
                    type="button"
                    className={chipMode === "all" ? "chosen" : ""}
                    onClick={() => setChipMode("all")}
                  >
                    Apply all selected
                  </button>
                </div>
              </div>

              <section className="subpanel stack production">
                <label>
                  Wardrobe source
                  <select
                    value={catalogMode ? "catalog" : "llm"}
                    onChange={(e) =>
                      setCatalogMode(e.target.value === "catalog")
                    }
                  >
                    <option value="llm">LLM generated</option>
                    <option value="catalog">
                      Wardrobe catalog
                      {catalog &&
                        ` (${catalog.collections.length} ${catalog.collections.length === 1 ? "set" : "sets"})`}
                    </option>
                  </select>
                </label>
                {catalogMode && !ctx.health.paths.wardrobe_catalog_path && (
                  <small className="error">
                    Check the wardrobe catalog path in Settings.
                  </small>
                )}
                {catalogMode && catalog && (
                  <>
                    <div className="row wrap presets">
                      {catalog.categories.map((category) => (
                        <button
                          key={category}
                          aria-pressed={categories.includes(category)}
                          className={
                            categories.includes(category) ? "chosen" : ""
                          }
                          onClick={() => {
                            setCategories(toggle(categories, category));
                            setCollectionIds([]);
                          }}
                        >
                          {category}
                        </button>
                      ))}
                    </div>
                    <label>
                      Pin collections
                      <select
                        value=""
                        onChange={(e) =>
                          setCollectionIds(
                            toggle(collectionIds, Number(e.target.value)),
                          )
                        }
                      >
                        <option disabled value="">
                          {collectionIds.length
                            ? "Add another collection…"
                            : "Cycle through matching collections"}
                        </option>
                        {catalog.collections
                          .filter(
                            (c) =>
                              (!categories.length ||
                                categories.includes(c.category)) &&
                              !collectionIds.includes(c.id),
                          )
                          .map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.number} · {c.name}
                            </option>
                          ))}
                      </select>
                    </label>
                    {!!collectionIds.length && (
                      <div className="row wrap presets">
                        {catalog.collections
                          .filter((c) => collectionIds.includes(c.id))
                          .map((c) => (
                            <button
                              key={c.id}
                              className="chosen"
                              onClick={() =>
                                setCollectionIds(toggle(collectionIds, c.id))
                              }
                            >
                              {c.name}
                              <X />
                            </button>
                          ))}
                      </div>
                    )}
                    <div className="grid">
                      <Quantity
                        label="Outfits"
                        value={outfits}
                        max={25}
                        set={setOutfits}
                      />
                      <Quantity
                        label="Lingerie sets"
                        value={lingerie}
                        max={25}
                        set={setLingerie}
                      />
                    </div>
                  </>
                )}
                <label>
                  <input
                    type="checkbox"
                    checked={runPortrait}
                    onChange={(e) => setRunPortrait(e.target.checked)}
                  />
                  Generate editorial portrait PNG (ComfyUI)
                </label>

                {runPortrait && (
                  <>
                    <div className="grid">
                      <Quantity
                        label="Face candidates"
                        value={faces}
                        max={6}
                        set={setFaces}
                      />
                      <Quantity
                        label="Outfit previews"
                        value={looks}
                        min={0}
                        max={6}
                        set={setLooks}
                      />
                    </div>
                    {!!looks && (
                      <label>
                        Render outfits
                        <select
                          value={timing}
                          onChange={(e) => setTiming(e.target.value)}
                        >
                          <option value="during_batch">During batch</option>
                          <option value="after_face_pick">
                            After I pick a face
                          </option>
                        </select>
                      </label>
                    )}
                    <small>
                      Per character · {faces} faces × 0.7 min · up to{" "}
                      {batchLooks} looks × 0.9 min
                    </small>
                  </>
                )}
              </section>
              <div className="stack presets">
                <small>
                  Pass 4 Gemma directives ({selectedPresets.length}/
                  {presets.length} selected)
                </small>
                <div className="row wrap">
                  {presets.map((p) => {
                    const on = selectedPresets.includes(p.id);
                    return (
                      <button
                        key={p.id}
                        type="button"
                        className={on ? "chosen" : ""}
                        aria-pressed={on}
                        title={p.text}
                        onClick={() => togglePreset(p.id)}
                      >
                        {on && <Check size={14} />}
                        {p.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <label>
                Additional Pass 4 note (optional)
                <textarea
                  rows={2}
                  placeholder="Extra tone notes, pacing cues, or guardrails appended to every Pass 4 run…"
                  value={customNote}
                  onChange={(e) => setCustomNote(e.target.value)}
                />
              </label>

              <div className="grid batch-options">
                <label>
                  <input
                    type="checkbox"
                    checked={useTaste}
                    onChange={(e) => setUseTaste(e.target.checked)}
                  />
                  Apply active taste rules in Pass 4
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={runGrader}
                    onChange={(e) => setRunGrader(e.target.checked)}
                  />
                  Run playtest & score evaluation
                </label>
                {runGrader && (
                  <label>
                    Playtest turns
                    <input
                      type="number"
                      min={2}
                      max={24}
                      value={turns}
                      onChange={(e) =>
                        setTurns(
                          Math.max(
                            2,
                            Math.min(24, Number(e.target.value) || 8),
                          ),
                        )
                      }
                    />
                  </label>
                )}
              </div>

              {runGrader && (
                <details className="persona">
                  <summary>
                    Playtest persona ·{" "}
                    {Object.keys(personas).find(
                      (k) => personas[k] === persona,
                    ) || "Custom"}
                  </summary>
                  <div className="stack presets">
                    <div className="row wrap">
                      {Object.entries(personas).map(([label, text]) => (
                        <button
                          key={label}
                          type="button"
                          className={persona === text ? "chosen" : ""}
                          onClick={() => setPersona(text)}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                    <input
                      aria-label="Playtest persona"
                      value={persona}
                      onChange={(e) => setPersona(e.target.value)}
                    />
                  </div>
                </details>
              )}
            </fieldset>
          </section>
        </div>
      )}
    </>
  );
}

function Quantity({
  label,
  value,
  set,
  min = 1,
  max,
}: {
  label: string;
  value: number;
  set: (n: number) => void;
  min?: number;
  max: number;
}) {
  return (
    <label>
      {label} ({min}–{max})
      <select value={value} onChange={(e) => set(Number(e.target.value))}>
        {Array.from({ length: max - min + 1 }, (_, i) => (
          <option key={i}>{min + i}</option>
        ))}
      </select>
    </label>
  );
}
