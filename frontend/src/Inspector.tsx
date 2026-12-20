import { useState } from "react";
import {
  ArrowUpRight,
  ChartColumn,
  Images,
  MessageSquareText,
  Pencil,
  RefreshCw,
  Save,
  Trash2,
} from "lucide-react";
import { WardrobeCatalog } from "./WardrobeCatalog";
import { CastingGallery } from "./Casting";
import { BatchItem } from "./batchReview";
import {
  Delta,
  EvaluationActions,
  Feedback,
  ScoreBars,
  scripts,
  Transcript,
} from "./Evaluation";
import { Portrait, VisualFields } from "./Portrait";
import { api, Context, enc, Input, notify, Row, useJob, useLoad } from "./ui";

export function Inspector({
  ctx,
  item,
  pending,
  remove,
}: {
  ctx: Context;
  item: BatchItem;
  pending: boolean;
  remove: () => void;
}) {
  const name = item.name;
  const person = ctx.people.find((p) => p.name === name);
  const path = "characters/" + enc(name);
  const [revision, setRevision] = useState(0);
  const card = useLoad<Row>(path, revision);
  const report = useLoad<Row>(
    item.latest_run_id ? "grader/runs/" + enc(item.latest_run_id) : "",
  );
  const [casting, setCasting] = useState(false);
  const [draft, setDraft] = useState<Row>();
  const [saving, setSaving] = useState(false);
  const [renderSuggested, suggestRender] = useState(false);
  const [gradeSuggested, suggestGrade] = useState(false);
  const { busy, start, progress } = useJob();
  const compare =
    report && report.id !== item.initial_run_id && item.initial_overall != null;

  function change() {
    ctx.dirty(true);
    setDraft({ ...draft });
  }

  function overview() {
    setCasting(false);
    if (draft && ctx.leave()) setDraft(undefined);
  }

  async function save() {
    if (!draft || !card) return;
    const before = card.data;
    const after = draft.data;
    const visuals = (data: Row) =>
      JSON.stringify([
        data.extensions.visual_profile,
        data.extensions.wardrobe_profile,
      ]);
    const prose = (data: Row) =>
      JSON.stringify([
        data.description,
        data.first_mes,
        data.post_history_instructions,
        data.extensions.escalation_profile.takeover_style,
      ]);
    setSaving(true);
    try {
      const sync = !!person?.avatar;
      await api(path + "?sync_png=" + sync, "PUT", draft);
      ctx.dirty(false);
      setDraft(undefined);
      setRevision((v) => v + 1);
      if (visuals(before) !== visuals(after)) suggestRender(true);
      if (prose(before) !== prose(after)) suggestGrade(true);
      await ctx.refreshRoster();
      notify(
        sync
          ? "Card saved and PNG synced"
          : "Card saved. Generate or upload an avatar to embed it.",
      );
    } finally {
      setSaving(false);
    }
  }

  async function regrade() {
    const scenario = report?.scenario ?? {
      persona: Object.values(scripts)[0],
      turns: 8,
    };
    await start("grader/run", {
      ...scenario,
      characters: [name],
      replay_of: report?.replay_source,
    });
    await ctx.refreshRoster();
    suggestGrade(false);
    notify("Evaluation updated for " + name);
  }

  return (
    <section className="inspector panel" aria-label="Character inspector">
      <div className="inspector-heading">
        <div className="between">
          <h2>{name}</h2>
          <div className="row wrap">
            <button onClick={() => ctx.openFromBatch(0, name)}>
              <ArrowUpRight /> Open full Editor
            </button>
            <button onClick={() => ctx.openFromBatch(1, name)}>
              <Images /> Open in Datasets (LoRA)
            </button>
            <button
              className="icon danger"
              title="Delete character"
              aria-label="Delete character"
              disabled={pending || saving || busy}
              onClick={remove}
            >
              <Trash2 />
            </button>
          </div>
        </div>
        <div className="between inspector-tabs">
          <div className="tabs">
            <button
              className={!draft && !casting ? "active" : ""}
              disabled={saving}
              onClick={overview}
            >
              <ChartColumn /> Overview & evaluation
            </button>
            <button
              className={draft ? "active" : ""}
              disabled={!card || busy}
              onClick={() => {
                setCasting(false);
                if (!draft) setDraft(structuredClone(card));
              }}
            >
              <Pencil /> Quick Edit
            </button>
            <button
              className={casting ? "active" : ""}
              disabled={!card || saving}
              onClick={() => {
                if (draft && !ctx.leave()) return;
                setDraft(undefined);
                setCasting(true);
              }}
            >
              <Images />
              Casting & Looks
            </button>
          </div>
          <small>
            {(person?.lint ?? item.lint)
              ? `${person?.lint ?? item.lint} lint notes`
              : "Lint clear"}
          </small>
        </div>
      </div>

      {card && casting && (
        <div className="inspector-body stack">
          {item.wardrobe_collection && (
            <small>Batch wardrobe · {item.wardrobe_collection.name}</small>
          )}
          <CastingGallery
            ctx={ctx}
            name={name}
            card={card}
            requested={item.requested_looks}
          />
        </div>
      )}
      {card && !casting && (
        <div className="inspector-body stack" key={draft ? "edit" : "review"}>
          <div className="spotlight">
            <div className="stack look">
              <Portrait
                ctx={ctx}
                name={name}
                card={draft ?? card}
                onUpdate={() => suggestRender(false)}
              />
              {renderSuggested && (
                <small className="gold">
                  Visuals saved. Regenerate the portrait to see the new look.
                </small>
              )}
            </div>
            {draft ? (
              <fieldset className="quick-fields grid" disabled={saving}>
                <div className="wide row">
                  <WardrobeCatalog
                    label="Assign from catalog"
                    name={name}
                    dirty={ctx.isDirty}
                    onApply={(updated) => {
                      setDraft(updated);
                      setRevision((v) => v + 1);
                      suggestRender(true);
                      ctx.refreshRoster();
                    }}
                  />
                </div>
                <VisualFields
                  extensions={draft.data.extensions}
                  change={change}
                  fullOutfit
                />
              </fieldset>
            ) : (
              <div className="stack evaluation">
                <div>
                  <h3>{item.archetype}</h3>
                  {item.pitch && <p>{item.pitch}</p>}
                </div>
                <div className="tags">
                  {card.data.tags.map((tag: string) => (
                    <span key={tag}>{tag}</span>
                  ))}
                  {item.chips?.map((chip) => (
                    <span
                      key={chip}
                      className="directive"
                      title="Applied Pass 4 directive"
                    >
                      {chip}
                    </span>
                  ))}
                </div>
                {report ? (
                  <>
                    <div className="between overall">
                      <div className="row wrap">
                        <strong>
                          {report.overall}
                          <small> / 100</small>
                        </strong>
                        {compare && (
                          <Delta
                            current={report.overall}
                            original={item.initial_overall!}
                          />
                        )}
                        {compare && (
                          <small>vs {item.initial_overall} initial</small>
                        )}
                      </div>
                      <small>
                        {item.grade_count}{" "}
                        {item.grade_count === 1 ? "evaluation" : "evaluations"}
                      </small>
                    </div>
                    <ScoreBars
                      report={report}
                      baseline={compare ? item.scores : null}
                      compact
                    />
                  </>
                ) : item.latest_run_id ? (
                  <p>Loading evaluation…</p>
                ) : (
                  <div className="stack">
                    <small>
                      {item.initial_overall != null
                        ? `Original batch grade · ${item.initial_overall}/100. Report removed.`
                        : item.error || "This character has no evaluation yet."}
                    </small>
                    <button disabled={busy} onClick={regrade}>
                      <RefreshCw /> Grade character
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>

          {draft ? (
            <>
              <fieldset disabled={saving} className="grid">
                <Input
                  obj={draft.data.extensions.escalation_profile}
                  k="takeover_style"
                  change={change}
                  rows={4}
                />
                <Input
                  obj={draft.data}
                  k="post_history_instructions"
                  change={change}
                  rows={4}
                />
                <Input
                  obj={draft.data}
                  k="description"
                  change={change}
                  rows={6}
                  wide
                />
                <Input
                  obj={draft.data}
                  k="first_mes"
                  label="First message"
                  change={change}
                  rows={6}
                  wide
                />
              </fieldset>
              <div className="row quick-actions">
                {ctx.isDirty && <small className="gold">Unsaved changes</small>}
                <button disabled={saving} onClick={overview}>
                  Cancel
                </button>
                <button
                  className="primary"
                  disabled={saving || !ctx.isDirty}
                  onClick={save}
                >
                  <Save />{" "}
                  {saving
                    ? "Saving…"
                    : person?.avatar
                      ? "Save & Sync PNG"
                      : "Save card"}
                </button>
              </div>
            </>
          ) : (
            <>
              {busy && progress}
              {report && (
                <>
                  <Feedback report={report} />
                  {gradeSuggested && !busy && (
                    <small className="gold">
                      The card changed since this playtest. Re-grade to update
                      its scores.
                    </small>
                  )}
                  <EvaluationActions
                    key={report.id}
                    ctx={ctx}
                    report={report}
                    busy={busy}
                    regrade={regrade}
                    onChanged={() => {
                      setRevision((v) => v + 1);
                      suggestGrade(true);
                    }}
                  />
                  <details
                    className="transcript"
                    key={report.id + "-transcript"}
                  >
                    <summary>
                      <MessageSquareText /> Playtest transcript ·{" "}
                      {report.turns.length} turns
                    </summary>
                    <button
                      className="flat"
                      onClick={() => ctx.openFromBatch(2, name, report.id)}
                    >
                      <ArrowUpRight /> Compare in Grader
                    </button>
                    <Transcript report={report} />
                  </details>
                </>
              )}
              <details className="card-prose">
                <summary>Bio and first message</summary>
                <p>{card.data.description}</p>
                <p>{card.data.first_mes}</p>
              </details>
            </>
          )}
        </div>
      )}
    </section>
  );
}
