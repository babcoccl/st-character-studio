import { useEffect, useRef, useState } from "react";
import { Library, X } from "lucide-react";
import { api, enc, notify, Row, useLoad } from "./ui";

export type Collection = {
  id: number;
  number: string;
  name: string;
  category: string;
  palette: string;
  signature_look: string;
  outfit_count: number;
  lingerie_count: number;
};
export type Catalog = { categories: string[]; collections: Collection[] };
type Detail = Collection & { outfits: Row[]; lingerie: Row[] };

export function toggle<T>(values: T[], item: T) {
  return values.includes(item)
    ? values.filter((v) => v !== item)
    : [...values, item];
}

export function outfitText(item: Row) {
  const bottom = item.bottom?.trim();
  return [
    item.top,
    /^n\/?a\b|^none$/i.test(bottom) ? "" : bottom,
    item.footwear,
  ]
    .filter(Boolean)
    .join(" · ");
}

type Props = {
  label: string;
  name?: string;
  onApply?: (card: Row) => void;
  dirty?: boolean;
};

export function WardrobeCatalog(props: Props) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button onClick={() => setOpen(true)}>
        <Library />
        {props.label}
      </button>
      {open && <Browser {...props} close={() => setOpen(false)} />}
    </>
  );
}

function Browser({
  name,
  onApply,
  dirty,
  close,
}: Props & { close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [category, setCategory] = useState("");
  const [query, setQuery] = useState("");
  const [selected, select] = useState<number>();
  const [catalog, setCatalog] = useState<Catalog>();
  const [error, setError] = useState("");
  useEffect(() => {
    dialog.current?.showModal();
    api<Catalog>("wardrobe-catalog")
      .then(setCatalog)
      .catch((err) => setError(err.message));
  }, []);
  const matches =
    catalog?.collections.filter(
      (c) =>
        (!category || c.category === category) &&
        [c.name, c.palette, c.signature_look, c.number].some((text) =>
          text.toLowerCase().includes(query.trim().toLowerCase()),
        ),
    ) ?? [];
  const id = matches.find((c) => c.id === selected)?.id ?? matches[0]?.id;
  const detail = useLoad<Detail>(id ? "wardrobe-catalog/" + id : "");
  return (
    <dialog
      className="portrait-dialog panel catalog"
      ref={dialog}
      onClose={close}
      aria-label="Wardrobe catalog"
    >
      <div className="between">
        <h2>Wardrobe catalog</h2>
        <button className="icon" aria-label="Close catalog" onClick={close}>
          <X />
        </button>
      </div>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {catalog && (
        <>
          <input
            type="search"
            placeholder="Search collections, palettes or signature looks"
            aria-label="Search collections"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <div className="row wrap presets">
            {["", ...catalog.categories].map((c) => (
              <button
                key={c}
                aria-pressed={category === c}
                className={category === c ? "chosen" : ""}
                onClick={() => setCategory(c)}
              >
                {c || "All categories"}
              </button>
            ))}
          </div>
          <div className="catalog-body">
            <div className="stack catalog-list">
              <small>
                {matches.length}{" "}
                {matches.length === 1 ? "collection" : "collections"}
              </small>
              {matches.map((c) => (
                <button
                  key={c.id}
                  className={id === c.id ? "chosen" : ""}
                  aria-pressed={id === c.id}
                  onClick={() => select(c.id)}
                >
                  <strong>
                    {c.number} · {c.name}
                  </strong>
                  <small>{c.palette}</small>
                  <small>
                    {c.outfit_count} outfits · {c.lingerie_count} lingerie
                  </small>
                </button>
              ))}
            </div>
            {detail ? (
              <Preview key={id} {...{ detail, name, dirty, onApply, close }} />
            ) : (
              <p>{id ? "Loading collection…" : "No matching collections"}</p>
            )}
          </div>
        </>
      )}
    </dialog>
  );
}

function Preview({
  detail,
  name,
  dirty,
  onApply,
  close,
}: Omit<Props, "label"> & { detail: Detail; close: () => void }) {
  const [checked, setChecked] = useState<{
    outfits: number[];
    lingerie: number[];
  }>({ outfits: [], lingerie: [] });
  const [mode, setMode] = useState("replace");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const total = checked.outfits.length + checked.lingerie.length;
  async function apply(selection: Row) {
    if (!name || !onApply) return;
    setBusy(true);
    try {
      const updated = await api(
        "characters/" + enc(name) + "/wardrobe/apply-catalog",
        "POST",
        { collection_id: detail.id, mode, ...selection },
      );
      onApply(updated);
      notify("Wardrobe saved for " + name);
      close();
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }
  return (
    <div className="stack catalog-preview">
      <div className="catalog-items">
        <h3>{detail.name}</h3>
        <p>{detail.signature_look}</p>
        {(["outfits", "lingerie"] as const).map((kind) => (
          <section key={kind}>
            <h3>
              {kind === "outfits" ? "Outfits" : "Lingerie"} ·{" "}
              {detail[kind].length}
            </h3>
            {detail[kind].map((piece, index) => (
              <label key={index}>
                {name && (
                  <input
                    type="checkbox"
                    checked={checked[kind].includes(index)}
                    onChange={() =>
                      setChecked({
                        ...checked,
                        [kind]: toggle(checked[kind], index),
                      })
                    }
                  />
                )}
                <span>
                  {kind === "outfits"
                    ? outfitText(piece)
                    : [piece.bra, piece.panties].join(" · ")}
                  {piece.vibe && <small>{piece.vibe}</small>}
                </span>
              </label>
            ))}
          </section>
        ))}
      </div>
      {name && (
        <fieldset disabled={busy || dirty} className="stack catalog-actions">
          {dirty && (
            <small>Save your card edits before applying a collection.</small>
          )}
          {error && (
            <span role="alert" className="error">
              {error}
            </span>
          )}
          <div className="row wrap">
            <select
              aria-label="Apply mode"
              value={mode}
              onChange={(e) => setMode(e.target.value)}
            >
              <option value="replace">Replace existing</option>
              <option value="append">Append to existing</option>
            </select>
            <small>Save to {name}</small>
          </div>
          <div className="row wrap">
            <button
              className="primary"
              disabled={!total}
              onClick={() =>
                apply({
                  outfit_indices: checked.outfits,
                  lingerie_indices: checked.lingerie,
                })
              }
            >
              Apply checked ({total})
            </button>
            <button
              onClick={() => apply({ sample_outfits: 5, sample_lingerie: 5 })}
            >
              Sample 5 + 5
            </button>
            <button onClick={() => apply({})}>Apply full collection</button>
          </div>
        </fieldset>
      )}
    </div>
  );
}
