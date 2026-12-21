export const groups = [
  {
    title: "Physical Appearance & Look",
    pools: "Appearance pools",
    fields: {
      ethnicity_heritage: "Ethnicity / Heritage",
      hair_color: "Hair color",
      hair_style: "Hair length & style",
      eye_color: "Eye color",
      body_type: "Build & figure",
      style_vibe: "Style / aesthetic",
      distinguishing_features: "Features / details",
    },
  },
  {
    title: "Identity & Story",
    pools: "Identity pools",
    fields: {
      age_bracket: "Age bracket",
      genre_setting: "Genre / setting",
      occupation_context: "Occupation / Role",
      core_motivation: "Core motivation",
      personality_contrast: "Personality traits & contrast",
    },
  },
];

export const dimensions: Record<string, string> = Object.assign(
  {},
  ...groups.map((g) => g.fields),
);
export type Pools = Record<string, string[]>;
export type Constraints = {
  include: Pools;
  exclude: Pools;
  global_exclude: string[];
  custom_twist: string;
};

export const empty: Constraints = {
  include: {},
  exclude: {},
  global_exclude: [],
  custom_twist: "",
};

export function addValues(current: string[], raw: string) {
  const values = [...current];
  for (const text of raw.split(",")) {
    const value = text.trim();
    if (value && !values.some((v) => v.toLowerCase() === value.toLowerCase()))
      values.push(value);
  }
  return values;
}

export function reset(rules: Constraints, keys: string[]) {
  const include = { ...rules.include };
  const exclude = { ...rules.exclude };
  for (const key of keys) {
    delete include[key];
    delete exclude[key];
  }
  return { ...rules, include, exclude };
}

function bans(rules: Constraints, key: string) {
  return [...(rules.exclude[key] || []), ...rules.global_exclude].map((x) =>
    x.toLowerCase(),
  );
}

export function allowed(rules: Constraints, key: string, value: string) {
  const choices = rules.include[key];
  return (
    (!choices?.length || choices.includes(value)) &&
    !bans(rules, key).some((term) => value.toLowerCase().includes(term))
  );
}

export function conflicts(rules: Constraints, pools: Pools) {
  const errors: Record<string, string> = {};
  for (const key of Object.keys(dimensions)) {
    const include = rules.include[key] || [];
    const duplicate = include.find((v) =>
      bans(rules, key).includes(v.toLowerCase()),
    );
    const options = include.length ? include : pools[key] || [];
    if (duplicate)
      errors[key] =
        "Remove “" + duplicate + "” from Include or Do Not Include.";
    else if (options.length && !options.some((v) => allowed(rules, key, v)))
      errors[key] =
        "No choices left. Remove an exclusion or add a custom value.";
  }
  return errors;
}

export function mode(count: number, batch: boolean) {
  if (!count) return "Random";
  if (count === 1) return "Fixed";
  return (batch ? "Cycles " : "Picks 1 of ") + count;
}

export function selectionCount(rules: Constraints, key: string) {
  return (
    rules.include[key]?.filter((value) => allowed(rules, key, value)).length ||
    0
  );
}

export function summary(
  rules: Constraints,
  keys: string[],
  batch: boolean,
  locked: Record<string, boolean> = {},
) {
  const counts = keys.map((k) => (locked[k] ? 1 : selectionCount(rules, k)));
  const fixed = counts.filter((n) => n === 1).length;
  const multiple = counts.filter((n) => n > 1).length;
  const excluded = keys.reduce(
    (n, k) => n + (rules.exclude[k]?.length || 0),
    0,
  );
  return (
    [
      fixed && fixed + " fixed",
      multiple && multiple + (batch ? " cycling" : " multi-pick"),
      excluded && excluded + " excluded",
    ]
      .filter(Boolean)
      .join(" · ") || "All random"
  );
}
