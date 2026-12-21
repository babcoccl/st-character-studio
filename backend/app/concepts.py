import json
import random
import re
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from . import cards
from .config import LOCK, atomic

Value = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
]
Pool = Annotated[list[Value], Field(min_length=1, max_length=1000)]
DEFAULTS = json.loads(Path(__file__).with_name("concept_pools.json").read_bytes())
APPEARANCE = (
    "ethnicity_heritage",
    "hair_color",
    "hair_style",
    "eye_color",
    "body_type",
    "style_vibe",
    "distinguishing_features",
)
IDENTITY = (
    "age_bracket",
    "genre_setting",
    "occupation_context",
    "core_motivation",
    "personality_contrast",
)


class Pools(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ethnicity_heritage: Pool = DEFAULTS["ethnicity_heritage"]
    hair_color: Pool = DEFAULTS["hair_color"]
    hair_style: Pool = DEFAULTS["hair_style"]
    eye_color: Pool = DEFAULTS["eye_color"]
    body_type: Pool = DEFAULTS["body_type"]
    style_vibe: Pool = DEFAULTS["style_vibe"]
    distinguishing_features: list[Value] = Field(
        default=DEFAULTS["distinguishing_features"], max_length=1000
    )
    genre_setting: Pool
    age_bracket: Pool
    visual_palette: Pool = DEFAULTS["visual_palette"]
    occupation_context: Pool
    core_motivation: Pool
    personality_contrast: Pool


def unique(values):
    result = {}
    for value in values:
        result.setdefault(value.casefold(), value)
    return list(result.values())


class Constraints(BaseModel):
    include: dict[str, list[Value]] = {}
    exclude: dict[str, list[Value]] = {}
    global_exclude: list[Value] = []

    @field_validator("include", "exclude")
    @classmethod
    def normalize(cls, fields):
        if fields.keys() - Pools.model_fields.keys():
            raise ValueError("Unknown trait dimension")
        return {key: unique(values) for key, values in fields.items() if values}

    def bans(self, key):
        return self.exclude.get(key, []) + self.global_exclude


class Preset(Constraints):
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")
    custom_twist: str = ""


def presets(ws, *, save=None, delete=None):
    path = ws.data / "drafter_presets.json"
    with LOCK:
        saved = json.loads(path.read_bytes()) if path.exists() else {}
        if save:
            saved[save.name] = save.model_dump()
        if delete is not None:
            saved.pop(delete, None)
        if save or delete is not None:
            atomic(path, saved)
        return list(saved.values())


class Roll(Constraints):
    locked: dict[str, str] = {}
    previous: dict[str, str] = {}
    genre_filter: str = ""
    count: int = Field(default=1, ge=1, le=100)

    @field_validator("locked", "previous")
    @classmethod
    def dimensions(cls, value):
        if value.keys() - Pools.model_fields.keys():
            raise ValueError("Unknown wildcard dimension")
        return value


def deck(ws, update=None):
    path = ws.data / "concept_pools.json"
    with LOCK:
        saved = json.loads(path.read_bytes()) if path.exists() else {}
        merged = DEFAULTS | saved
        if update is not None:
            # A legacy settings client only knows about the original six pools.
            merged.update(update.model_dump(exclude_unset=True))
        pools = Pools.model_validate(merged).model_dump()
        if pools != saved:
            atomic(path, pools)
        return pools


def banned(value, terms):
    return any(term.casefold() in value.casefold() for term in terms)


def candidates(ws, request: Roll):
    pools = deck(ws)
    choices = {}
    for key, pool in pools.items():
        label = key.replace("_", " ").capitalize()
        allowed = request.include.get(key, [])
        locked = request.locked.get(key)
        if key == "visual_palette" and not allowed and locked is None:
            continue  # Derived from the selected look unless explicitly pinned.
        bans = request.bans(key)
        for value in allowed:
            if any(value.casefold() == term.casefold() for term in bans):
                raise ValueError(
                    f"{label}: {value} is included and excluded. Remove it from one list."
                )
        options = allowed or pool
        if locked is not None:
            if allowed and locked not in allowed:
                raise ValueError(f"{label}: unlock {locked} or add it to Include.")
            if not locked.strip() and key != "distinguishing_features":
                raise ValueError(f"{label}: enter a value or unlock this trait.")
            options = [locked.strip()]
        elif key == "genre_setting" and request.genre_filter:
            options = [
                v for v in options if request.genre_filter.casefold() in v.casefold()
            ]
            if not options:
                raise ValueError("No setting matches this genre")
        elif not options and key == "distinguishing_features":
            options = [""]
        options = [v for v in options if not banned(v, bans)]
        if not options:
            raise ValueError(
                f"{label}: no choices remain. Remove an exclusion or include a different value."
            )
        if len(set(options)) > 1:
            options = [v for v in options if v != request.previous.get(key)]
        choices[key] = options
    return choices


def palette(seeds):
    return ", ".join(
        value + {"hair_color": " hair", "eye_color": " eyes"}.get(key, "")
        for key in APPEARANCE
        if (value := seeds.get(key))
    )


def roll(ws, request, *, cfg=None):
    choices = candidates(ws, request)
    roster = [card for _, card in cards.roster(cfg or ws.cfg)]
    traits = [cards.traits(c) for c in roster]
    texts = []
    for card in roster:
        data = card["data"]
        extensions = {
            k: v for k, v in data["extensions"].items() if k != "constraints_summary"
        }
        texts.append(
            json.dumps(
                {**data, "extensions": extensions}, ensure_ascii=False
            ).casefold()
        )

    def overlaps(key, value):
        if not value:
            return 0
        value = value.casefold()
        part = {"hair_color": "hair", "eye_color": "eyes"}.get(key)
        hits = 0
        for person, text in zip(traits, texts):
            trait = person[part].casefold() if part else ""
            if value in text or (
                trait and re.search(r"\b" + re.escape(trait) + r"\b", value)
            ):
                hits += 1
        return hits

    weights = {
        key: {v: 1 / (1 + overlaps(key, v)) for v in options}
        for key, options in choices.items()
    }
    rolls = []
    for _ in range(request.count):
        seeds = {
            key: random.choices(list(values), weights=list(values.values()), k=1)[0]
            for key, values in weights.items()
        }
        fresh = {k: weights[k][v] == 1 for k, v in seeds.items()}
        if "visual_palette" not in seeds:
            seeds["visual_palette"] = palette(seeds)
            if banned(seeds["visual_palette"], request.bans("visual_palette")):
                seeds["visual_palette"] = ", ".join(
                    seeds[k] for k in APPEARANCE if seeds[k]
                )
            if banned(seeds["visual_palette"], request.bans("visual_palette")):
                raise ValueError(
                    "Visual palette conflicts with an exclusion. Adjust your look details."
                )
            fresh["visual_palette"] = all(fresh[key] for key in APPEARANCE)
        rolls.append(
            dict(
                seeds=seeds,
                fresh=fresh,
                novelty_score=round(100 * sum(fresh.values()) / len(fresh)),
            )
        )
    return {"rolls": rolls}
