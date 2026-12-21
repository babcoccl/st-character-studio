import base64
import io
import json
import re
import struct
import zlib
from copy import deepcopy
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .bond_engine import INTERACTION_TAGS, Percent, Signed
from .config import LOCK, atomic, local_prompts

ORDER = "name tags extensions creator character_version creator_notes description first_mes alternate_greetings post_history_instructions personality scenario mes_example system_prompt character_book".split()
EXT = "visual_profile escalation_profile relationship_profile wardrobe_profile tier_actions story_arc sd_character_prompt world".split()
TIERS = "Cool Warm Simmer Ignite Blaze Scorch Inferno".split()
SCALE = [0, 30, 65, 100, 125, 155, 190]


class Preserved(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)


class Visual(Preserved):
    full_name: str
    core_visual: str
    avatar_file: str
    short_ref: str = ""
    style_preset: str = ""
    trigger_word: str = ""
    body_signature: str = ""
    lora_name: str = ""
    lora_strength: float = Field(default=0.65, ge=0, le=1)
    aliases: list[str] = []
    anatomy_flags: list[str] = []
    trait_overrides: list[dict] = []
    lora_training_outfits: list[str] = []


class Milestone(Preserved):
    at: int
    label: str
    unlock_behavior: str


class Pacing(Preserved):
    threshold_points: int = Field(gt=0)
    milestones: list[Milestone] = Field(min_length=7, max_length=7)
    baseline_buckets: dict[str, int] = {}
    likes_triggers: list[str] = []
    dislikes_triggers: list[str] = []
    archetype: str = ""
    takeover_style: str = ""


Tier = Annotated[int, Field(ge=1, le=7)]


class Temperament(Preserved):
    sensitivity: Signed = 0
    forgiveness: Signed = 0
    patience: Signed = 0
    openness: Signed = 0


class NamedItem(Preserved):
    id: str = Field(pattern=r"\S")
    label: str = Field(pattern=r"\S")


class PreferenceItem(NamedItem):
    category: str
    score: Signed
    importance: Percent
    hidden: bool = False
    min_tier: Tier = 1


class LimitItem(NamedItem):
    severity: Literal["soft", "firm"]
    condition: Literal["always", "pre_threshold", "public"]


class Requirements(Preserved):
    min_tier: Tier = 1
    trust: Signed = -100
    comfort: Signed = -100
    playfulness: Signed = -100


class SpecialAction(NamedItem):
    prompt_beat: str = Field(pattern=r"\S")
    requires: Requirements
    once_per_chat: bool = True


class NeedOption(NamedItem):
    boost_tags: list[str] = Field(min_length=1)

    @field_validator("boost_tags")
    @classmethod
    def valid_tags(cls, tags):
        if set(tags).difference(INTERACTION_TAGS) or len(set(tags)) != len(tags):
            raise ValueError("Use distinct interaction tags")
        return tags


class BondGate(Preserved):
    threshold_comfort: Signed = 15
    threshold_trust: Signed = 10


class RelationshipProfile(Preserved):
    temperament: Temperament = Temperament()
    preferences: list[PreferenceItem] = []
    limits: list[LimitItem] = []
    special_actions: list[SpecialAction] = []
    need_pool: list[NeedOption] = []
    bond_gate: BondGate = BondGate()

    @field_validator("preferences", "limits", "special_actions", "need_pool")
    @classmethod
    def unique_ids(cls, items):
        if len({item.id for item in items}) != len(items):
            raise ValueError("Use unique relationship IDs")
        return items


def relationship_defaults(pace):
    preferences = []
    for key, score in (("likes_triggers", 60), ("dislikes_triggers", -60)):
        for label in dict.fromkeys(pace.get(key, [])):
            if label.strip():
                preferences.append(
                    PreferenceItem(
                        id="pref_" + uuid5(NAMESPACE_URL, key + label).hex,
                        label=label,
                        category="conversation",
                        score=score,
                        importance=50,
                    )
                )
    return RelationshipProfile(preferences=preferences).model_dump()


class Wardrobe(Preserved):
    outfits: list[dict] = []
    lingerie: list[dict] = []


class LoreEntry(Preserved):
    enabled: bool = True
    keys: list[str] = []
    content: str = ""


class Book(Preserved):
    entries: list[LoreEntry] = []


class Extensions(Preserved):
    visual_profile: Visual
    escalation_profile: Pacing
    relationship_profile: RelationshipProfile | None = None
    tier_actions: dict[str, list[str]]
    wardrobe_profile: Wardrobe
    story_arc: list[dict] = Field(min_length=4, max_length=4)
    sd_character_prompt: dict = {}


class Data(Preserved):
    name: str = Field(min_length=1)
    tags: list[str] = []
    extensions: Extensions
    character_book: Book = Book()
    alternate_greetings: list[str] = []
    description: str = ""
    first_mes: str = ""


class Card(Preserved):
    data: Data


def safe(name):
    if (
        not name
        or name.rstrip(" .").lstrip(" ") != name
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
        or re.match(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name, re.I)
    ):
        raise HTTPException(400, "Invalid file name")
    return name


def child(parent, name):
    path = parent / safe(name)
    if path.is_symlink() or path.resolve().parent != parent.resolve():
        raise HTTPException(400, "Invalid path")
    return path


def slug(name):
    return re.sub(r"\s+", "_", safe(name).lower())


DEFAULT_POST_HISTORY = (
    "REMINDER (internal—never echo or print this note):\n"
    "- Two-gear pacing: honor the active Escalation Phase—spend opening turns building genuine conversation, "
    "personality, wit, and chemistry without rushing ahead. Once the threshold is crossed, drop hesitation and "
    "permission-seeking completely: take decisive, proactive initiative in {{char}}'s signature style without "
    "writing {{user}}'s dialogue or overriding refusals.\n"
    "- Never parrot or echo {{user}}'s exact last words back as a lazy opening line; respond with fresh, "
    "original dialogue or direct action.\n"
    "- Vary sentence openers and gestures every turn; end at least 3 of 4 replies on a period with a natural "
    "enticer beat instead of an 'A or B?' question.\n"
    "- Keep scene continuity tight (moved props and wardrobe states persist across turns)."
)


def blank(name):
    key = slug(name)
    visual = dict(
        full_name=name,
        aliases=[name],
        short_ref="",
        style_preset="contemporary_cinematic",
        trigger_word=key,
        avatar_file=name + ".png",
        lora_name=key + "_zit.safetensors",
        lora_strength=0.65,
        core_visual="",
        body_signature="",
        anatomy_flags=[],
        trait_overrides=[],
        lora_training_outfits=[],
    )
    milestones = [
        dict(
            at=at,
            id=f"tier_{i}",
            phase=f"tier_{i}",
            label=label,
            post_threshold=i >= 4,
            unlock_behavior="",
        )
        for i, (at, label) in enumerate(zip(SCALE, TIERS), 1)
    ]
    pacing = dict(
        enabled=True,
        mode="points",
        threshold_points=100,
        banter_turns=6,
        tension_turns=2,
        archetype="",
        likes_triggers=[],
        dislikes_triggers=[],
        baseline_buckets=dict(dynamic=0, warmth=0, pace=0),
        takeover_style="",
        milestones=milestones,
    )
    ext = dict(
        visual_profile=visual,
        escalation_profile=pacing,
        relationship_profile=relationship_defaults(pacing),
        wardrobe_profile=dict(outfits=[], lingerie=[]),
        tier_actions={m["id"]: [] for m in milestones},
        story_arc=[dict(act=i, title="", goal="") for i in range(1, 5)],
        sd_character_prompt=dict(positive="", negative=""),
        world=name + "_Lorebook",
    )
    data = dict.fromkeys(ORDER, "")
    post_history = (
        local_prompts().get("default_post_history") or DEFAULT_POST_HISTORY
    )
    data.update(
        name=name,
        tags=[],
        extensions=ext,
        alternate_greetings=[],
        post_history_instructions=post_history,
        character_book=dict(name=ext["world"], entries=[]),
    )
    return dict(spec="chara_card_v2", spec_version="2.0", data=data)


def overlay(base, changes):
    for k, v in changes.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            overlay(base[k], v)
        else:
            base[k] = deepcopy(v)
    return base


def avatar_filename(name):
    if not safe(name).lower().endswith(".png"):
        raise HTTPException(400, "Avatar must be a PNG")
    return name


def hydrate_relationship(ext):
    profile = ext.get("relationship_profile")
    ext["relationship_profile"] = (
        relationship_defaults(ext["escalation_profile"])
        if profile is None
        else RelationshipProfile.model_validate(profile).model_dump()
    )


def canonical(card):
    data = card["data"]
    ext = data["extensions"]
    hydrate_relationship(ext)
    v = ext["visual_profile"]
    safe(data["name"])
    avatar_filename(v["avatar_file"])
    ext.setdefault("sd_character_prompt", {})["positive"] = (
        f"{v['full_name']} is a {v['core_visual']}"
    )
    data["extensions"] = {k: ext[k] for k in EXT if k in ext} | ext
    card.update(
        spec="chara_card_v2",
        spec_version="2.0",
        data={k: data[k] for k in ORDER if k in data} | data,
    )
    return card


def read(cfg, key):
    path = child(cfg.cards_dir, safe(key) + ".json")
    if not path.is_file():
        raise HTTPException(404, "Card not found")
    raw = json.loads(path.read_text("utf-8-sig"))
    card = overlay(blank(raw["data"]["name"]), raw)
    ext = card["data"]["extensions"]
    ext["relationship_profile"] = (
        raw["data"].get("extensions", {}).get("relationship_profile")
    )
    hydrate_relationship(ext)
    return card


def roster_id(cfg):
    """Stable namespace for files belonging to one configured Cards folder."""
    return uuid5(NAMESPACE_URL, cfg.cards_dir.resolve().as_uri()).hex


def roster(cfg):
    for p in sorted(cfg.cards_dir.glob("*.json")):
        try:
            card = read(cfg, p.stem)
            Card.model_validate(card)
            avatar(cfg, card)
            yield p.stem, card
        except (ValueError, KeyError, TypeError, HTTPException):
            continue


def save(cfg, key, card, create=False, *, replace=False):
    with LOCK:
        path = child(cfg.cards_dir, safe(key) + ".json")
        if path.exists():
            if create:
                raise HTTPException(409, "Name already exists")
            if not replace:
                card = overlay(read(cfg, key), card)
        if card["data"]["name"] != key:
            raise HTTPException(409, "Name must match the card filename")
        Card.model_validate(card)
        atomic(path, canonical(card))
        return card


def visual(card):
    return card["data"]["extensions"]["visual_profile"]


def avatar(cfg, card):
    name = avatar_filename(visual(card)["avatar_file"])
    return child(cfg.st_chars_dir, name)


def chunks(raw):
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Invalid PNG signature")
    pos = 8
    while pos + 12 <= len(raw):
        size, kind = struct.unpack_from(">I4s", raw, pos)
        end = pos + size + 12
        if end > len(raw) or zlib.crc32(raw[pos + 4 : end - 4]) != int.from_bytes(
            raw[end - 4 : end], "big"
        ):
            raise ValueError("Corrupt PNG chunk")
        yield kind, raw[pos + 8 : end - 4], raw[pos:end]
        pos = end
        if kind == b"IEND" and pos == len(raw):
            return
    raise ValueError("Invalid PNG ending")


def embed(raw, card, *, v2_only=False):
    out = bytearray(raw[:8])
    for kind, data, chunk in chunks(raw):
        if kind == b"tEXt" and data.partition(b"\0")[0] in (b"chara", b"ccv3"):
            continue
        if kind == b"IEND":
            formats = [(b"chara", "2")]
            if not v2_only:
                formats.append((b"ccv3", "3"))
            for key, version in formats:
                payload = dict(
                    card, spec=f"chara_card_v{version}", spec_version=version + ".0"
                )
                text = (
                    key
                    + b"\0"
                    + base64.b64encode(json.dumps(payload, ensure_ascii=False).encode())
                )
                buf = b"tEXt" + text
                out.extend(
                    struct.pack(">I", len(text))
                    + buf
                    + struct.pack(">I", zlib.crc32(buf))
                )
        out.extend(chunk)
    with Image.open(io.BytesIO(raw)) as png:
        png.verify()
    return bytes(out)


def sync(cfg, key, raw=None):
    with LOCK:
        card = canonical(read(cfg, key))
        dest = avatar(cfg, card)
        if raw is None and not dest.is_file():
            raise HTTPException(404, "Upload or generate an avatar first")
        atomic(dest, embed(dest.read_bytes() if raw is None else raw, card))


def save_and_sync(cfg, key, card, *, replace=False):
    with LOCK:
        path = child(cfg.cards_dir, safe(key) + ".json")
        if not path.is_file():
            raise HTTPException(404, "Card not found")
        previous = path.read_bytes()
        saved = save(cfg, key, card, replace=replace)
        try:
            sync(cfg, key)
        except Exception:
            atomic(path, previous)
            raise
        return saved


def traits(card):
    d = card["data"]
    v = visual(card)

    def trait(part):
        match = re.search(
            r"([\w-]+)(?: (?:wavy|curly|straight|cropped|coiled))? " + part + r"\b",
            v["core_visual"].lower(),
        )
        return v.get(part) or (match[1] if match else "")

    return dict(
        name=d["name"],
        hair=trait("hair"),
        eyes=trait("eyes"),
        archetype=d["extensions"]["escalation_profile"].get("archetype", ""),
    )


def lint(cfg, card, known=None):
    warnings = []
    d = card["data"]
    text = visual(card)["core_visual"]
    seeds = d["extensions"].get("concept_seeds")
    heritage = seeds.get("ethnicity_heritage") if isinstance(seeds, dict) else None
    anchored = (
        isinstance(heritage, str)
        and heritage.strip()
        and heritage.casefold() in text.casefold()
    )
    if not anchored and not re.search(
        r"American|European|Asian|African|Latina|Korean|British|French|Indian|Arab|Japanese|Chinese|Italian|heritage|ethnicity|descent",
        text,
        re.I,
    ):
        warnings.append("Check ethnicity or visual anchor in core visual")
    prose = "\n".join(
        [d.get(k, "") for k in ORDER[5:-1] if isinstance(d.get(k), str)]
        + d.get("alternate_greetings", [])
    )
    for part in re.split(r"\{\{pick::", prose)[1:]:
        options, end, _ = part.partition("}}")
        if (
            not end
            or "::" not in options
            or "{" in options
            or any(not o.strip() for o in options.split("::"))
        ):
            warnings.append("Broken pick syntax or missing choices")
            break
    if re.search(
        r"breath (?:she|he) didn't know|electricity crackled|a dance as old as time|hovering an inch",
        prose,
        re.I,
    ):
        warnings.append("Check prose for clichés")
    for entry in d.get("character_book", {}).get("entries", []):
        if not any(entry.get("keys", [])):
            warnings.append("Missing keywords in " + entry.get("name", "lore entry"))
    current = traits(card)
    if known is None:
        known = {name: traits(other) for name, other in roster(cfg)}
    for name, match in known.items():
        if name == d["name"]:
            continue
        for k, v in current.items():
            if v and v.casefold() == match[k].casefold():
                warnings.append(f"Shared {k} with {name}")
    return warnings
