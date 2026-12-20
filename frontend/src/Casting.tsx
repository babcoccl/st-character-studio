import { useEffect, useRef, useState } from "react";
import { Check, Dices, Plus, ScanFace, Trash2, X } from "lucide-react";
import { api, Context, enc, notify, Row, useJob, useLoad } from "./ui";

type ImageEntry = { id: string; url: string };
type Shot = ImageEntry & {
  outfit_index: number;
  outfit_label: string;
  vibe: string;
  face_changed: boolean;
  stale: boolean;
};
type Manifest = {
  faces: ImageEntry[];
  selected_face_id: string | null;
  outfits: Shot[];
  available_outfits: Row[];
};

export function nextLooks(
  size: number,
  shots: Pick<Shot, "outfit_index" | "stale">[],
  count: number,
) {
  const ready = new Set(
    shots.filter((s) => !s.stale).map((s) => s.outfit_index),
  );
  return Array.from({ length: size }, (_, i) => i)
    .filter((i) => !ready.has(i))
    .slice(0, count);
}

function Lightbox({
  image,
  close,
}: {
  image: { url: string; label: string };
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => ref.current?.showModal(), []);
  return (
    <dialog
      ref={ref}
      aria-label={image.label}
      className="portrait-dialog panel casting-lightbox"
      onClose={close}
    >
      <div className="between">
        <strong>{image.label}</strong>
        <button className="icon" onClick={close} aria-label="Close image">
          <X />
        </button>
      </div>
      <img src={image.url} alt={image.label} />
    </dialog>
  );
}

export function CastingGallery({
  ctx,
  name,
  card,
  requested = 3,
}: {
  ctx: Context;
  name: string;
  card: Row;
  requested?: number;
}) {
  const path = "characters/" + enc(name) + "/casting";
  const data = useLoad<Manifest>(path, ctx.version);
  const { busy, start, progress } = useJob();
  const [pending, setPending] = useState(false);
  const [zoom, setZoom] = useState<{ url: string; label: string }>();
  const [faces, setFaces] = useState(3);
  const [count, setCount] = useState(requested || 3);
  const [specific, setSpecific] = useState("");
  if (!data) return <small>Loading casting…</small>;
  const size = data.available_outfits.length;
  const stale = data.outfits.filter((s) => s.stale && s.outfit_index < size);
  const changed = stale.filter((s) => s.face_changed).length;
  const next = nextLooks(size, data.outfits, count);
  const disabled = busy || pending;

  async function render(kind: string, body: Row) {
    try {
      await start(path + "/" + kind, body);
      setSpecific("");
    } finally {
      await ctx.refreshRoster();
    }
  }
  async function action(endpoint: string, message: string, method = "POST") {
    setPending(true);
    try {
      await api(path + endpoint, method);
      await ctx.refreshRoster();
      notify(message);
    } finally {
      setPending(false);
    }
  }
  function thumb(image: ImageEntry, label: string, active = false) {
    return (
      <button
        className={"casting-thumb" + (active ? " selected" : "")}
        aria-label={"Enlarge " + label}
        onClick={() => setZoom({ url: image.url, label })}
      >
        <img src={image.url + "?thumb=true"} alt={label} />
        {active && (
          <span>
            <Check />
            Active avatar
          </span>
        )}
      </button>
    );
  }
  return (
    <div className="casting stack">
      <div className="between">
        <h3>
          <ScanFace />
          Face casting · {data.faces.length}
        </h3>
        <div className="row">
          <select
            aria-label="New faces"
            value={faces}
            onChange={(e) => setFaces(Number(e.target.value))}
          >
            {[1, 3].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
          <button
            disabled={disabled}
            onClick={() =>
              render("faces", {
                count: faces,
                visual_profile: card.data.extensions.visual_profile,
              })
            }
          >
            <Plus />
            Roll faces
          </button>
        </div>
      </div>
      {busy && progress}
      {!!data.faces.length && (
        <div className="casting-grid">
          {data.faces.map((face) => {
            const active = face.id === data.selected_face_id;
            return (
              <div className="casting-tile" key={face.id}>
                {thumb(face, "Face " + Number(face.id.slice(5)), active)}
                {!active && (
                  <div className="row">
                    <button
                      disabled={disabled}
                      onClick={() =>
                        action(
                          "/faces/" + face.id + "/select",
                          "Avatar updated",
                        )
                      }
                    >
                      Use as avatar
                    </button>
                    <button
                      disabled={disabled}
                      className="icon danger"
                      aria-label={"Delete " + face.id}
                      onClick={() =>
                        action("/faces/" + face.id, "Face removed", "DELETE")
                      }
                    >
                      <Trash2 />
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
      <div className="between look-heading">
        <h3>Outfit lookbook · {data.outfits.length}</h3>
        {!!size && (
          <div className="row wrap">
            <select
              aria-label="Outfit to render"
              value={specific}
              onChange={(e) => setSpecific(e.target.value)}
            >
              <option value="">Next outfits</option>
              {data.available_outfits.map((o, i) => (
                <option key={i} value={i}>
                  {i + 1} · {o.top || o.bottom}
                </option>
              ))}
            </select>
            {!specific && (
              <select
                aria-label="Outfits to render"
                value={Math.min(count, size)}
                onChange={(e) => setCount(Number(e.target.value))}
              >
                {Array.from({ length: Math.min(6, size) }, (_, i) => (
                  <option key={i}>{i + 1}</option>
                ))}
              </select>
            )}
            <button
              disabled={disabled || (!specific && !next.length)}
              onClick={() =>
                render("outfits", {
                  outfit_indices: specific ? [Number(specific)] : next,
                })
              }
            >
              <Plus />
              Render outfits
            </button>
          </div>
        )}
      </div>
      {!size && <small>Add outfits in Wardrobe to render a lookbook.</small>}
      {!!stale.length && (
        <div role="status" className="between stale">
          <span>
            {changed
              ? changed +
                (changed === 1 ? " shot was" : " shots were") +
                " rendered with a previous face"
              : stale.length +
                (stale.length === 1
                  ? " shot uses a previous outfit"
                  : " shots use previous outfits")}
          </span>
          <button
            disabled={disabled}
            onClick={() => render("outfits", { rerender_all: true })}
          >
            Re-render outfits with active face
          </button>
        </div>
      )}
      <div className="casting-grid looks">
        {data.outfits.map((shot) => (
          <div className="casting-tile" key={shot.id}>
            {thumb(shot, shot.outfit_label)}
            <strong>{shot.outfit_label}</strong>
            <small>{shot.vibe}</small>
            {shot.outfit_index < size ? (
              <button
                disabled={disabled}
                onClick={() =>
                  render("outfits", { outfit_index: shot.outfit_index })
                }
              >
                <Dices />
                Re-roll
              </button>
            ) : (
              <small>Removed from wardrobe</small>
            )}
            <button
              disabled={disabled}
              onClick={() =>
                action(
                  "/outfits/" + shot.id + "/promote-stage1",
                  "Shot sent to Stage-1",
                )
              }
            >
              Send to Stage-1
            </button>
          </div>
        ))}
      </div>
      {zoom && <Lightbox image={zoom} close={() => setZoom(undefined)} />}
    </div>
  );
}
