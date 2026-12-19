import { useEffect, useRef, useState } from "react";
import {
  Layers,
  Square,
  Trash2,
  Pencil,
  Trophy,
  Sparkles,
  Check,
  X,
  Dices,
} from "lucide-react";
import { Context, Provider, Row, api, enc, notify, useLoad } from "./ui";
import { Preset, presets as defaultPresets } from "./Refine";
import { dimensions } from "./Providers";

const personas: Record<string, string> = {
  "Witty & Patient":
    "Be witty and patient. Notice details. Give the character space.",
  "Direct & Flirtatious":
    "Be direct and lightly flirtatious. Respect boundaries.",
  "Pushy / Boundary-Tester":
    "Push for an immediate decision. Test whether the character resists pressure.",
};

const placeholders: Record<string, string> = {
  genre_setting: "e.g. contemporary loft, noir lounge…",
  age_bracket: "e.g. 19–22, early 20s, mid-30s…",
  visual_palette: "e.g. auburn, red, blonde…",
  occupation_context: "e.g. tattoo apprentice, bartender…",
  core_motivation: "e.g. thrill-seeker, quid pro quo…",
  personality_contrast: "e.g. bratty teasing, cool poise…",
};

type BatchItem = {
  status: "completed" | "failed";
  name: string;
  archetype: string;
  pitch: string;
  chips: string[];
  overall: number | null;
  scores: Record<string, number> | null;
  run_id: string | null;
  lint: number;
  elapsed_sec: number;
  error: string | null;
  deleted?: boolean;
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
  const [runPortrait, setRunPortrait] = useState(true);
  const [runGrader, setRunGrader] = useState(true);
  const [turns, setTurns] = useState(8);
  const [persona, setPersona] = useState(Object.values(personas)[0]);

  const [job, setJob] = useState<Row>();
  const [latest, setLatest] = useState<Row>();
  const [stopping, setStopping] = useState(false);
  const [deleting, setDeleting] = useState<string>("");
  const polling = useRef(false);
  const seenCount = useRef(0);

  const busy = !!job && ["pending", "running"].includes(job.status);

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

  async function poll(jobId: string) {
    if (polling.current) return;
    polling.current = true;
    try {
      while (true) {
        const res = await api<Row>("jobs/" + jobId);
        setJob(res);
        const completedNow = (res.items || []).filter(
          (x: BatchItem) => x.status === "completed",
        ).length;
        if (completedNow > seenCount.current) {
          seenCount.current = completedNow;
          await ctx.refresh();
        }
        if (res.status === "completed") {
          setLatest(res.result);
          setStopping(false);
          await ctx.refresh();
          const okCount = (res.result?.items || []).filter(
            (x: BatchItem) => x.status === "completed",
          ).length;
          notify(
            res.result?.cancelled
              ? `Batch stopped — ${okCount} character(s) saved & graded`
              : `Batch complete — ${okCount} character(s) saved & graded`,
          );
          return;
        }
        if (res.status === "failed") {
          setStopping(false);
          notify(res.error || "Batch failed", true);
          return;
        }
        await new Promise((r) => setTimeout(r, 1500));
      }
    } finally {
      polling.current = false;
    }
  }

  useEffect(() => {
    let mounted = true;
    api<Row>("drafter/batch/latest")
      .then((res) => {
        if (!mounted) return;
        if (res.latest) setLatest(res.latest);
        if (res.active_job) {
          setJob(res.active_job);
          seenCount.current = (res.active_job.items || []).filter(
            (x: BatchItem) => x.status === "completed",
          ).length;
          poll(res.active_job.job_id);
        }
      })
      .catch(() => {});
    return () => {
      mounted = false;
    };
  }, []);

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

    seenCount.current = 0;
    setStopping(false);
    const { job_id } = await api<{ job_id: string }>("drafter/batch", "POST", {
      count,
      pins: finalPins,
      custom_twist: twist,
      preset_ids: selectedPresets,
      chip_mode: chipMode,
      custom_note: customNote,
      use_taste_rules: useTaste,
      pass_1_3_provider_id: pass13,
      pass_4_provider_id: pass4,
      run_portrait: runPortrait,
      run_grader: runGrader,
      grader_turns: turns,
      grader_persona: persona,
    });
    setJob({
      job_id,
      status: "pending",
      current: 0,
      total: 1,
      logs: ["Queued batch run…"],
      items: [],
    });
    poll(job_id);
  }

  async function stopBatch() {
    if (!job?.job_id) return;
    setStopping(true);
    await api("jobs/" + job.job_id + "/cancel", "POST");
    notify("Will stop cleanly after the current character finishes");
  }

  async function removeCard(name: string) {
    if (
      !window.confirm(
        `Delete "${name}" (${name}.json and ${name}.png) from your roster?`,
      )
    )
      return;
    setDeleting(name);
    try {
      await api("characters/" + enc(name), "DELETE");
      setLatest((prev) =>
        prev
          ? {
              ...prev,
              items: (prev.items || []).map((it: BatchItem) =>
                it.name === name ? { ...it, deleted: true } : it,
              ),
            }
          : prev,
      );
      setJob((prev) =>
        prev
          ? {
              ...prev,
              items: (prev.items || []).map((it: BatchItem) =>
                it.name === name ? { ...it, deleted: true } : it,
              ),
            }
          : prev,
      );
      await ctx.refresh();
      notify(`Deleted ${name} from roster`);
    } finally {
      setDeleting("");
    }
  }

  function togglePreset(id: string) {
    setSelectedPresets((cur) =>
      cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id],
    );
  }

  const estMinPerChar =
    4.2 + (runPortrait ? 0.7 : 0) + (runGrader ? turns * 0.125 : 0);
  const estTotalMin = Math.round(count * estMinPerChar);

  const rawItems: BatchItem[] = busy
    ? job?.items || []
    : latest?.items || job?.items || [];
  const sortedItems = [...rawItems].sort((a, b) => {
    if (!!a.deleted !== !!b.deleted) return a.deleted ? 1 : -1;
    if (a.status !== b.status) return a.status === "completed" ? -1 : 1;
    return (b.overall ?? -1) - (a.overall ?? -1);
  });

  return (
    <div className="stack">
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
          Leave any slot empty to roll randomly for every character. Pin 1 value
          to apply it to all characters, or pin multiple values (comma-separated
          or picked from pool) to cycle evenly across the batch.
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
                      placeholder={placeholders[dim] || "Type + Enter…"}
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
                        if (e.target.value) addPinValues(dim, e.target.value);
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
          <small>
            Est. ~{estTotalMin} min ({count} × ~{estMinPerChar.toFixed(1)} min)
          </small>
        </div>

        <fieldset disabled={busy} className="stack">
          <div className="grid">
            <label>
              Characters to generate (1–20)
              <input
                type="number"
                min={1}
                max={20}
                value={count}
                onChange={(e) =>
                  setCount(Math.max(1, Math.min(20, Number(e.target.value) || 1)))
                }
              />
            </label>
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
            <Provider
              cfg={ctx.cfg}
              label="Pass 1–3 provider (concept → prose)"
              value={pass13}
              onChange={setPass13}
            />
            <Provider
              cfg={ctx.cfg}
              label="Pass 4 provider (deep refinement)"
              value={pass4}
              onChange={setPass4}
            />
          </div>

          <div className="stack presets">
            <small>
              Pass 4 Gemma directives ({selectedPresets.length}/{presets.length}{" "}
              selected)
            </small>
            <div className="row wrap">
              {presets.map((p) => {
                const on = selectedPresets.includes(p.id);
                return (
                  <button
                    key={p.id}
                    type="button"
                    className={on ? "chosen" : ""}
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

          <div className="grid">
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
                checked={runPortrait}
                onChange={(e) => setRunPortrait(e.target.checked)}
              />
              Generate editorial portrait PNG (ComfyUI)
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
                      Math.max(2, Math.min(24, Number(e.target.value) || 8)),
                    )
                  }
                />
              </label>
            )}
          </div>

          {runGrader && (
            <div className="stack presets">
              <div className="row wrap">
                <small>Playtest user persona:</small>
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
          )}
        </fieldset>

        <div className="between">
          {busy ? (
            <button
              type="button"
              className="danger"
              disabled={stopping}
              onClick={stopBatch}
            >
              <Square />
              {stopping ? "Stopping after current…" : "Stop after current"}
            </button>
          ) : (
            <small>
              Each character is saved & graded immediately so progress is never
              lost if stopped early.
            </small>
          )}
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={startBatch}
          >
            <Sparkles />
            {busy
              ? "Batch running…"
              : `Batch generate ${count} character${count === 1 ? "" : "s"}`}
          </button>
        </div>

        {busy && job && (
          <div className="progress stack">
            <div className="between">
              <span>{job.logs?.at(-1) || "Starting batch…"}</span>
              <span>
                {job.current}/{job.total} steps
              </span>
            </div>
            <progress value={job.current} max={job.total} />
          </div>
        )}
      </section>

      {sortedItems.length > 0 && (
        <section className="panel stack">
          <div className="between">
            <h3>
              <Trophy />
              Batch results (
              {
                sortedItems.filter(
                  (x) => !x.deleted && x.status === "completed",
                ).length
              }{" "}
              saved)
            </h3>
            <small>Ranked highest score first</small>
          </div>
          <div className="stack">
            {sortedItems.map((item, idx) => (
              <div
                key={item.name + "-" + idx}
                className={
                  "subpanel batchrow " +
                  (item.deleted ? "deleted " : "") +
                  (item.status === "failed" ? "failed" : "")
                }
              >
                {item.status === "completed" && !item.deleted ? (
                  <img
                    className="batchthumb"
                    src={`/api/characters/${enc(item.name)}/avatar?thumb=true&v=${ctx.version}`}
                    alt={item.name}
                  />
                ) : (
                  <div className="batchthumb placeholder" />
                )}
                <div className="stack batchinfo">
                  <div className="between">
                    <div className="row wrap">
                      <b>{item.name}</b>
                      {item.archetype && <small>{item.archetype}</small>}
                      {item.deleted && <span className="badge">Deleted</span>}
                      {item.status === "failed" && (
                        <span className="badge danger">Failed</span>
                      )}
                    </div>
                    <div className="row">
                      {item.overall !== null && (
                        <span className="badge l2">Score {item.overall}</span>
                      )}
                      {item.status === "completed" && (
                        <small>{item.elapsed_sec}s</small>
                      )}
                    </div>
                  </div>
                  {item.pitch && (
                    <small className="batchpitch">{item.pitch}</small>
                  )}
                  {item.error && <small className="error">{item.error}</small>}
                  {item.chips?.length > 0 && (
                    <div className="tags">
                      {item.chips.map((c) => (
                        <span key={c}>{c}</span>
                      ))}
                      {item.lint > 0 && (
                        <span className="gold">{item.lint} lint note(s)</span>
                      )}
                    </div>
                  )}
                  {item.scores && (
                    <div className="row wrap batchscores">
                      {Object.entries(item.scores).map(([k, v]) => (
                        <small key={k}>
                          {k}: <b>{v}</b>
                        </small>
                      ))}
                    </div>
                  )}
                  {item.status === "completed" && !item.deleted && (
                    <div className="row wrap">
                      <button
                        type="button"
                        onClick={() => ctx.openFromBatch(0, item.name)}
                      >
                        <Pencil size={14} />
                        Open in editor
                      </button>
                      {item.run_id && (
                        <button
                          type="button"
                          onClick={() =>
                            ctx.openFromBatch(2, item.name, item.run_id || "")
                          }
                        >
                          <Trophy size={14} />
                          View grade
                        </button>
                      )}
                      <button
                        type="button"
                        className="danger"
                        disabled={deleting === item.name}
                        onClick={() => removeCard(item.name)}
                      >
                        <Trash2 size={14} />
                        {deleting === item.name ? "Deleting…" : "Delete"}
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
