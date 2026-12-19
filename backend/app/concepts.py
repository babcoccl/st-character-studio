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


class Pools(BaseModel):
    model_config = ConfigDict(extra="forbid")
    genre_setting: Pool
    age_bracket: Pool
    visual_palette: Pool
    occupation_context: Pool
    core_motivation: Pool
    personality_contrast: Pool


class Roll(BaseModel):
    locked: dict[str, Value] = {}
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
        if update is not None:
            atomic(path, update.model_dump())
        elif not path.exists():
            defaults = Pools.model_validate_json(
                Path(__file__).with_name("concept_pools.json").read_bytes()
            )
            atomic(path, defaults.model_dump())
        return Pools.model_validate_json(path.read_bytes()).model_dump()


def palette_hits(value, traits):
    palette = value.casefold()
    hits = 0
    for person in traits:
        hair = person["hair"].casefold()
        eyes = person["eyes"].casefold()
        hair_match = bool(hair and re.search(r"\b" + re.escape(hair) + r"\b", palette))
        eye_match = bool(eyes and re.search(r"\b" + re.escape(eyes) + r"\b", palette))
        hits += int(hair_match) + int(eye_match) + 3 * int(hair_match and eye_match)
    return hits


def roll(ws, request, *, cfg=None):
    choices = deck(ws)
    roster = [card for _, card in cards.roster(cfg or ws.cfg)]
    traits = [cards.traits(c) for c in roster]
    texts = [json.dumps(c["data"], ensure_ascii=False).casefold() for c in roster]
    if request.genre_filter and "genre_setting" not in request.locked:
        choices["genre_setting"] = [
            s
            for s in choices["genre_setting"]
            if request.genre_filter.casefold() in s.casefold()
        ]
        if not choices["genre_setting"]:
            raise ValueError("No setting matches this genre")
    for key, options in choices.items():
        if key in request.locked:
            choices[key] = [request.locked[key]]
        elif len(set(options)) > 1:
            choices[key] = [v for v in options if v != request.previous.get(key)]
    hits = {value: palette_hits(value, traits) for value in choices["visual_palette"]}
    weights = [1 / (1 + hits[value]) for value in choices["visual_palette"]]
    rolls = []
    for _ in range(request.count):
        seeds = {
            k: random.choices(options, weights=weights, k=1)[0]
            if k == "visual_palette"
            else random.choice(options)
            for k, options in choices.items()
        }
        fresh = {
            k: not any(v.casefold() in text for text in texts) for k, v in seeds.items()
        }
        if hits[seeds["visual_palette"]]:
            fresh["visual_palette"] = False
        rolls.append(
            dict(
                seeds=seeds,
                fresh=fresh,
                novelty_score=round(100 * sum(fresh.values()) / len(fresh)),
            )
        )
    return {"rolls": rolls}
