import { useEffect, useRef, useState } from "react";
import { Dices, Image, LoaderCircle, RefreshCw, Upload, X } from "lucide-react";
import { api, Context, enc, Input, notify, Row } from "./ui";

type Preview = { seed: number; version: string; preview_url: string };

export function VisualFields({
  extensions,
  change,
  fullOutfit = false,
}: {
  extensions: Row;
  change: () => void;
  fullOutfit?: boolean;
}) {
  const visual = extensions.visual_profile;
  const outfits = extensions.wardrobe_profile.outfits;
  const outfit = outfits[0] ?? {};
  function editOutfit() {
    outfits[0] = outfit;
    change();
  }
  return (
    <>
      <Input obj={visual} k="core_visual" rows={3} change={change} />
      <Input obj={visual} k="body_signature" rows={2} change={change} />
      <Input
        obj={outfit}
        k="top"
        label="Signature outfit · Top"
        change={editOutfit}
      />
      <Input
        obj={outfit}
        k="bottom"
        label="Signature outfit · Bottom"
        change={editOutfit}
      />
      {fullOutfit && (
        <>
          <Input obj={outfit} k="footwear" change={editOutfit} />
          <Input obj={outfit} k="vibe" change={editOutfit} />
        </>
      )}
    </>
  );
}

export function Portrait({
  ctx,
  name,
  card,
  onUpdate,
}: {
  ctx: Context;
  name: string;
  card: Row;
  onUpdate?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const path = "characters/" + enc(name);
  const person = ctx.people.find((p) => p.name === name);
  const current =
    person?.avatar === null ? "" : "/api/" + path + "/avatar?v=" + ctx.version;

  async function updated() {
    setOpen(false);
    onUpdate?.();
    await ctx.refreshRoster();
    notify("Avatar updated");
  }
  async function upload(image?: File) {
    if (!image || uploading) return;
    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", image);
      await api(path + "/avatar", "POST", form);
      await updated();
    } finally {
      setUploading(false);
      if (file.current) file.current.value = "";
    }
  }
  return (
    <div className="avatar-panel">
      <div
        className="portrait"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          upload(e.dataTransfer.files[0]);
        }}
      >
        {current ? <img src={current} alt={name + " portrait"} /> : <Image />}
      </div>
      <button disabled={uploading} onClick={() => setOpen(true)}>
        <RefreshCw /> Regenerate with ComfyUI
      </button>
      <input
        ref={file}
        type="file"
        hidden
        accept="image/png"
        onChange={(e) => upload(e.target.files?.[0])}
      />
      <button
        className="flat"
        disabled={uploading}
        onClick={() => file.current?.click()}
      >
        <Upload /> {uploading ? "Uploading…" : "Upload PNG"}
      </button>
      {open && (
        <PortraitRegenerator
          name={name}
          card={card}
          current={current}
          close={() => setOpen(false)}
          accept={updated}
        />
      )}
    </div>
  );
}

function PortraitRegenerator({
  name,
  card,
  current,
  close,
  accept,
}: {
  name: string;
  card: Row;
  current: string;
  close: () => void;
  accept: () => Promise<void>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [extensions, setExtensions] = useState<Row>(() =>
    structuredClone(card.data.extensions),
  );
  const [preview, setPreview] = useState<Preview>();
  const [changed, setChanged] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const path = "characters/" + enc(name) + "/portrait/";
  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  async function generate() {
    setBusy("render");
    setError("");
    try {
      const { visual_profile, wardrobe_profile } = extensions;
      const result = await api<Preview>(path + "preview", "POST", {
        visual_profile,
        wardrobe_profile,
      });
      setPreview(result);
      setChanged(false);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy("");
    }
  }

  async function finish(apply: boolean) {
    if (busy) return;
    if (!preview) return close();
    setBusy(apply ? "apply" : "discard");
    try {
      if (apply) {
        await api(path + "apply?version=" + preview.version, "POST");
        await accept();
      } else {
        await api(path + "preview?version=" + preview.version, "DELETE");
        close();
      }
    } catch (err) {
      if (apply) setError((err as Error).message);
      else {
        close();
        notify((err as Error).message, true);
      }
    } finally {
      setBusy("");
    }
  }

  return (
    <dialog
      ref={dialog}
      className="portrait-dialog panel"
      aria-labelledby="portrait-title"
      onCancel={(e) => {
        e.preventDefault();
        finish(false);
      }}
    >
      <div className="between">
        <div>
          <div className="eyebrow">ComfyUI · Editorial portrait</div>
          <h2 id="portrait-title">{name}</h2>
        </div>
        <button
          className="icon"
          aria-label="Close portrait preview"
          disabled={!!busy}
          onClick={() => finish(false)}
        >
          <X />
        </button>
      </div>
      <div className="portrait-layout">
        <figure>
          <figcaption>Current</figcaption>
          <div>
            {current ? <img src={current} alt="Current avatar" /> : "No avatar"}
          </div>
        </figure>
        <figure>
          <figcaption>New preview</figcaption>
          <div aria-live="polite">
            {busy === "render" ? (
              <span className="row">
                <LoaderCircle className="spin" /> Rendering…
              </span>
            ) : preview ? (
              <img src={preview.preview_url} alt="New portrait preview" />
            ) : (
              <Image />
            )}
          </div>
        </figure>
        <fieldset className="stack" disabled={!!busy}>
          <VisualFields
            extensions={extensions}
            change={() => {
              setExtensions({ ...extensions });
              setChanged(true);
            }}
          />
          <small>
            Edits here apply to this render only. Save card changes separately.
          </small>
        </fieldset>
      </div>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <div className="between portrait-foot">
        <div className="row">
          <button disabled={!!busy} onClick={() => finish(false)}>
            Discard
          </button>
          {preview && <small>Seed {preview.seed}</small>}
        </div>
        <div className="row wrap">
          <button
            className={!preview || changed ? "primary" : ""}
            disabled={!!busy}
            onClick={generate}
          >
            <Dices /> {preview && !changed ? "Re-roll (new seed)" : "Generate"}
          </button>
          {preview && (
            <button
              className="primary"
              disabled={!!busy || changed}
              onClick={() => finish(true)}
            >
              {busy === "apply" ? "Applying…" : "Accept & set as avatar"}
            </button>
          )}
        </div>
      </div>
    </dialog>
  );
}
