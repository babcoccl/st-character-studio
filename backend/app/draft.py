import asyncio
import json
import random
import re
import time
from copy import deepcopy
from datetime import datetime, timezone
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import batches, cards, casting, concepts as concept_pools, llm, wardrobe
from .config import LOCK, atomic, local_prompts
from .services import llm_provider


class TraitRequest(concept_pools.Constraints):
    locked: dict[str, str] = {}
    pins: dict[str, list[str]] = {}
    custom_twist: str = ""

    def roll_request(self):
        # New includes supersede multi-value pins, which supersede old locks.
        merged = {key: [value] for key, value in self.locked.items()}
        for key, values in self.pins.items():
            if cleaned := [v.strip() for v in values if v.strip()]:
                merged[key] = cleaned
        return concept_pools.Roll(
            include={
                key: values
                for key, values in merged.items()
                if key in concept_pools.Pools.model_fields and values[0].strip()
            }
            | self.include,
            exclude=self.exclude,
            global_exclude=self.global_exclude,
        )


class Draft(TraitRequest):
    brief: str = ""
    seeds: dict[str, str] = {}
    pinned_dimensions: list[str] = []
    provider_id: str | None = None
    generate_tier_actions: bool = True
    generate_wardrobe_and_arc: bool = True
    sharpen_takeover_and_pacing: bool = True
    sharpen_voice_and_greetings: bool = True
    add_deep_flavor_lorebook: bool = True
    use_taste_rules: bool = True
    local_direction_note: str = ""
    profile: int | None = Field(None, ge=0)
    concept: dict = {}
    card: dict = {}


def mock_prop(exclusions):
    for prop in ("map", "scroll", "poster", "sketch", "blueprint"):
        if not concept_pools.banned(prop, exclusions):
            return prop
    raise ValueError("Global exclusions leave no available mock story prop.")


def concepts(existing, seeds=None, exclusions=()):
    seeds = seeds or {}
    used = {c["name"].casefold() for c in existing}
    required = {
        "hair": ", ".join(
            filter(None, (seeds.get("hair_color"), seeds.get("hair_style")))
        ),
        "eyes": seeds.get("eye_color"),
        "archetype": seeds.get("occupation_context"),
    }
    hooks = (
        "searching for a lost city",
        "following an unsigned letter",
        f"guarding a borrowed {mock_prop(exclusions)}",
        "investigating a vanished train",
        "seeking a missing heir",
        "tracking a mysterious signal",
    )
    hooks = [hook for hook in hooks if not concept_pools.banned(hook, exclusions)]
    if len(hooks) < 3:
        raise ValueError("Global exclusions leave fewer than three mock story hooks.")
    options = []
    for name, hair, eyes, role in [
        ("Mira Vale", "silver", "violet", "Cartographer"),
        ("Orla Reed", "chestnut", "blue", "Archivist"),
        ("Tess Lane", "blonde", "gray", "Pilot"),
        ("Nora Ash", "raven", "teal", "Detective"),
        ("Ari West", "auburn", "green", "Architect"),
        ("Zoe Quinn", "sandy", "gold", "Botanist"),
    ]:
        traits = dict(hair=hair, eyes=eyes, archetype=role)
        if any(
            not required[key] and c[key].casefold() == value.casefold()
            for key, value in traits.items()
            for c in existing
        ):
            continue
        base = name
        suffix = 2
        while name.casefold() in used:
            name = f"{base} {suffix}"
            suffix += 1
        traits.update({k: v for k, v in required.items() if v})
        pitch = f"A {traits['archetype'].lower()} {hooks[len(options)]}."
        options.append(dict(name=name, pitch=pitch, **traits))
        if len(options) == 3:
            break
    return dict(concepts=options)


def starter_relationship(prop="map"):
    return cards.RelationshipProfile(
        temperament=dict(sensitivity=10, forgiveness=25, patience=15, openness=30),
        preferences=[
            dict(
                id="pref_" + key,
                label=label,
                category="conversation",
                score=score,
                importance=70,
                hidden=hidden,
                min_tier=1,
            )
            for key, label, score, hidden in [
                ("curiosity", "Curiosity", 65, False),
                ("detail", "Remembering small details", 80, True),
                ("team", "Solving clues together", 75, True),
                ("humor", "Dry humor", 50, False),
                ("pressure", "Impatient demands", -60, True),
            ]
        ],
        limits=[
            dict(
                id="limit_pressure",
                label="Rushing a decision",
                severity="soft",
                condition="pre_threshold",
            ),
            dict(
                id="limit_confidence",
                label="Sharing a private story",
                severity="firm",
                condition="public",
            ),
        ],
        special_actions=[
            dict(
                id=f"share_{prop}",
                label=f"Shares a hidden {prop}",
                prompt_beat=f"Unfold the hidden {prop} for {{{{user}}}}.",
                requires=dict(min_tier=2, trust=12, comfort=10, playfulness=0),
            ),
            dict(
                id="reveal_goal",
                label="Confides a guarded ambition",
                prompt_beat="Explain why finding the city matters to you.",
                requires=dict(min_tier=3, trust=28, comfort=20, playfulness=5),
            ),
        ],
        need_pool=[
            dict(
                id="need_novelty",
                label="Ready for adventure",
                boost_tags=["spontaneous_idea", "bold_dare"],
            ),
            dict(
                id="need_company",
                label="Looking for company",
                boost_tags=["teamwork", "active_listening"],
            ),
            dict(
                id="need_laughter",
                label="Needs a laugh",
                boost_tags=["witty_banter", "shared_humor"],
            ),
        ],
    ).model_dump()


def sample(step, c, seeds=None, prop="map"):
    seeds = seeds or {}
    look = concept_pools.palette(seeds)
    name = cards.safe(c["name"])
    ext = cards.blank(name)["data"]["extensions"]
    if step == 2:
        v = ext["visual_profile"]
        v.update(
            core_visual=f"35-year-old Italian woman with {c['hair']} hair and {c['eyes']} eyes",
            short_ref=c["archetype"],
            body_signature="Tall, upright stance",
            hair=c["hair"],
            eyes=c["eyes"],
            anatomy_flags=["natural proportions"],
            trait_overrides=[dict(find="cloak", replace="coat")],
            lora_training_outfits=["Navy coat with boots", "Linen shirt and jeans"],
        )
        if look:
            v["core_visual"] = f"Adult, {seeds.get('age_bracket', 'Any adult')}. {look}"
            v["body_signature"] = seeds.get("body_type", v["body_signature"])
        pace = ext["escalation_profile"]
        pace.update(
            archetype=c["archetype"],
            likes_triggers=["Curiosity"],
            dislikes_triggers=["Impatience"],
            takeover_style="Set the route and begin the journey.",
        )
        for milestone, action in zip(
            pace["milestones"],
            ["Listen", "Ask", "Hint", "Lead", "Choose", "Reveal", "Resolve"],
        ):
            milestone["unlock_behavior"] = action
        return dict(
            visual_profile=v,
            escalation_profile=pace,
            relationship_profile=starter_relationship(prop),
        )
    return dict(
        description=f"{name} is a determined {c['archetype'].lower()}. {c['pitch']}"
        + (f"\n\nAPPEARANCE\n{look}" if look else ""),
        creator_notes="Adventure mystery",
        first_mes=f"I roll out the {prop}. “Do you see it?”",
        alternate_greetings=[
            f"The {{{{pick::{prop}::chart}}}} unfolds.",
            "A {{pick::bell::chime}} rings.",
        ],
        character_book=dict(
            name=name + "_Lorebook",
            entries=[
                lore_entry(i, place, prop)
                for i, place in enumerate(
                    ["Station", "Compass", "Guide", "Harbor", "Archivist"]
                )
            ],
        ),
    )


def lore_entry(index, name, prop="map"):
    return dict(
        id=index,
        name=name,
        keys=[name.lower(), prop],
        enabled=True,
        sticky=0,
        priority=5,
        insertion_order=index,
        content=f"The {prop} bears a hidden reference to the {name.lower()}.",
    )


class Pitch(BaseModel):
    name: str = Field(min_length=1)
    hair: str = Field(min_length=1)
    eyes: str = Field(min_length=1)
    archetype: str = Field(min_length=1)
    pitch: str = Field(min_length=1)


class Profiles(BaseModel):
    visual_profile: cards.Visual
    escalation_profile: cards.Pacing
    relationship_profile: cards.RelationshipProfile


class Openings(BaseModel):
    description: str
    creator_notes: str
    first_mes: str
    alternate_greetings: list[str] = Field(min_length=2, max_length=2)
    character_book: cards.Book


class Refinement(BaseModel):
    tier_actions: dict[str, list[str]] | None = None
    wardrobe_profile: cards.Wardrobe | None = None
    story_arc: list[dict] | None = Field(None, min_length=4, max_length=4)
    takeover_style: str | None = None
    likes_triggers: list[str] | None = None
    dislikes_triggers: list[str] | None = None
    unlock_behaviors: list[str] | None = Field(None, min_length=7, max_length=7)
    description: str | None = None
    first_mes: str | None = None
    alternate_greetings: list[str] | None = None
    deep_lore: cards.LoreEntry | None = None


PASS_4_SYSTEM_PROMPT = """You are refining a SillyTavern v2 character card for immersive, high-craft roleplay between two characters ({{char}} and {{user}}).

The input draft (`previous`) is an initial structural pass. Your job is to SUBSTANTIVELY ELEVATE only the fields requested in the JSON schema into a vivid, distinctive, high-tension character card while preserving the character's core identity, appearance, setting, and voice.

CORE RULES:
1. High-Craft Register: Avoid generic filler, clichés, or vague placeholders. Write concrete, sensory, character-specific prose suited to {{char}}'s personality and the user's `local_direction_note`.
2. Two-Gear Pacing: Opening turns (`first_mes`, `alternate_greetings`, `tier_1`-`tier_3`) MUST build sharp banter, personality, tension, and rapport without rushing ahead on turn 1. Once the escalation threshold snaps (`tier_4`-`tier_7` and `takeover_style`), hesitation and permission-seeking drop away—{{char}} takes decisive, proactive initiative.
3. Zero Meta Leakage: NEVER mention tier names (Cool, Warm, Simmer, Ignite, Blaze, Scorch, Inferno), point numbers, or game mechanics inside any prose, greeting, unlock behavior, or action.
4. Weight Active Taste Rules & Direction: Prioritize the user's `local_direction_note` and any `taste_rules` heavily across every refined field.

FIELD BLUEPRINT (apply to every field present in the schema):
- `tier_actions`: Write 4 vivid, concrete, character-specific actions for EACH of `tier_1` through `tier_7` progressing steadily from grounded opening banter (`tier_1`) -> warmer rapport (`tier_2`) -> high-voltage pre-threshold tension (`tier_3`) -> decisive threshold takeover (`tier_4`) -> deepening intensity (`tier_5`-`tier_6`) -> peak climactic commitment (`tier_7`).
- `wardrobe_profile`: 3-4 distinctive, character-authentic `outfits` (`top`, `bottom`, `footwear`, `vibe`) with specific fabrics/cuts/colors, plus 3 matching underlayer sets (`bra`, `panties`).
- `story_arc`: Exactly 4 acts progressing from (1) charged arrival/hook -> (2) escalating tension & turning point -> (3) decisive threshold payoff -> (4) resonant resolution & momentum.
- `takeover_style`: A vivid, assertive paragraph specifying exactly how {{char}} seizes initiative the instant the threshold crosses—with zero hesitation or permission-seeking.
- `likes_triggers` (3-4) & `dislikes_triggers` (3-4): Specific psychological, conversational, and dynamic turn-ons and turn-offs.
- `unlock_behaviors` (7): Seven progressively stronger behavioral directives matching `tier_1`-`tier_7` (no tier names or points).
- `description`: Substantively elevate into a full, structured SillyTavern character sheet with clear sections: Intro Summary, `APPEARANCE`, `PERSONALITY`, `BACKGROUND`, `PACING & DYNAMICS`, `THRESHOLD & TAKEOVER`, `SETUP`, `FORMAT` (3rd person present tense, "..." speech, *...* actions, '...' inner thoughts, 180-320 words, never write {{user}}'s dialogue, enticer endings), and `VOICE (example)`.
- `first_mes` & `alternate_greetings` (2): Rich, atmospheric 3rd-person present-tense openings with sensory setting details, wardrobe cues, '...' inner thoughts, and `{{pick::option1::option2}}` macros preserved in both alternate greetings.
- `deep_lore`: One rich, keyword-triggered lorebook entry with 5-8 natural trigger `keys` detailing hidden motivations, private habits, tells, or signature props."""


def pass4_system_prompt(mock: bool = False) -> str:
    if not mock:
        override = local_prompts().get("pass4_system_prompt")
        if isinstance(override, str) and override.strip():
            return override.strip()
    return PASS_4_SYSTEM_PROMPT


def refinement_sample(request, data):
    out = {}
    prop = mock_prop(request.global_exclude)
    if request.generate_tier_actions:
        out["tier_actions"] = {
            f"tier_{i}": [
                f"Point out clue {i}.{j} on the {prop}" for j in range(1, 5)
            ]
            for i in range(1, 8)
        }
    if request.generate_wardrobe_and_arc:
        out["wardrobe_profile"] = dict(
            outfits=[
                dict(top="Jacket", bottom="Jeans", footwear="Boots", vibe="Travel"),
                dict(top="Blouse", bottom="Skirt", footwear="Heels", vibe="Evening"),
                dict(top="Sweater", bottom="Leggings", footwear="Flats", vibe="Lounge"),
            ],
            lingerie=[
                dict(bra="Black lace balconette", panties="Matching lace thong"),
                dict(bra="Sheer mesh bralette", panties="Sheer mesh bikini"),
                dict(bra="Strappy satin bra", panties="Satin G-string"),
            ],
        )
        out["story_arc"] = [
            dict(act=i, title=t, goal="Find the next landmark")
            for i, t in enumerate([prop.title(), "Journey", "Ruin", "Home"], 1)
        ]
    if request.sharpen_takeover_and_pacing:
        out.update(
            takeover_style="Take the lead with one purposeful gesture and a precise observation.",
            likes_triggers=[
                "Patient observation",
                "Witty composure",
                "Unflinching candor",
            ],
            dislikes_triggers=[
                "Dismissive interruptions",
                "Awkward hesitation",
                "Cliché flattery",
            ],
            unlock_behaviors=[
                "Study the room",
                "Share a clue",
                "Test their resolve",
                "Choose the route",
                "Open the gate",
                "Speak plainly",
                "Reveal the truth",
            ],
        )
    if request.sharpen_voice_and_greetings:
        out.update(
            description=data.get("description", "") + " Every pause is deliberate.",
            first_mes="“Look closer.” " + data.get("first_mes", ""),
            alternate_greetings=[
                "A {{pick::note::letter}} slips from my coat.",
                f"“You kept the {{{{pick::{prop}::key}}}}?”",
            ],
        )
    if request.add_deep_flavor_lorebook:
        out["deep_lore"] = lore_entry(5, "Watermark", prop)
    if not out:
        raise ValueError("Choose at least one refinement section")
    return out


def diff(card, patch):
    changes = []

    def propose(path, value):
        before = card
        for key in path.split("."):
            if before is None:
                break
            before = before[int(key)] if isinstance(before, list) else before.get(key)
        if value != before:
            changes.append(dict(path=path, before=before, after=value))

    extension = "data.extensions."
    pacing = extension + "escalation_profile."
    for key, value in patch.items():
        if key == "tier_actions":
            for tier, moves in value.items():
                propose(extension + "tier_actions." + tier, moves)
        elif key == "wardrobe_profile":
            for section, items in value.items():
                propose(extension + "wardrobe_profile." + section, items)
        elif key == "story_arc":
            for i, act in enumerate(value):
                for field in ["title", "goal"]:
                    propose(f"{extension}story_arc.{i}.{field}", act[field])
        elif key == "deep_lore":
            entries = card["data"].get("character_book", {}).get("entries", [])
            value["id"] = (
                max(
                    (x["id"] for x in entries if isinstance(x.get("id"), int)),
                    default=-1,
                )
                + 1
            )
            propose("data.character_book.entries", [*entries, value])
        elif key == "unlock_behaviors":
            for i, behavior in enumerate(value):
                propose(f"{pacing}milestones.{i}.unlock_behavior", behavior)
        elif key in ("takeover_style", "likes_triggers", "dislikes_triggers"):
            propose(pacing + key, value)
        elif key in ("description", "first_mes", "alternate_greetings"):
            propose("data." + key, value)
    return changes


def validate(index, result, existing, pinned_dimensions=()):
    if index == 1:
        pitches = [Pitch.model_validate(c, strict=True) for c in result["concepts"]]
        pinned = set(pinned_dimensions or ())
        skip = set()
        if "visual_palette" in pinned:
            skip.update({"hair", "eyes"})
        if pinned.intersection({"hair_color", "hair_style"}):
            skip.add("hair")
        if "eye_color" in pinned:
            skip.add("eyes")
        if pinned.intersection(
            {"occupation_context", "personality_contrast", "core_motivation"}
        ):
            skip.add("archetype")
        for k in ("name", "hair", "eyes", "archetype"):
            if k in skip:
                continue
            values = {getattr(c, k).strip().casefold() for c in pitches}
            if len(values) != 3 or values.intersection(
                c[k].casefold() for c in existing
            ):
                raise llm_provider.ProviderError(
                    "Concept overlap on " + k + ". Try another direction."
                )
    else:
        parsed = {2: Profiles, 3: Openings, 4: Refinement}[index].model_validate(
            result, strict=True
        )
        if index == 2:
            profile = parsed.relationship_profile
            if not (
                4 <= len(profile.preferences) <= 6
                and sum(p.hidden for p in profile.preferences) >= 2
                and len(profile.limits) == len(profile.special_actions) == 2
                and len(profile.need_pool) == 3
                and all(
                    a.requires.min_tier > 1
                    and max(
                        a.requires.trust, a.requires.comfort, a.requires.playfulness
                    )
                    > 0
                    for a in profile.special_actions
                )
            ):
                raise llm_provider.ProviderError(
                    "Incomplete starter relationship profile"
                )
            try:
                cards.avatar_filename(result["visual_profile"]["avatar_file"])
            except HTTPException as exc:
                raise llm_provider.ProviderError(exc.detail) from exc


def constraint_context(ws, request):
    rules = request.roll_request()
    seeds = request.seeds.copy()
    if rules.include or rules.exclude or rules.global_exclude:
        choices = concept_pools.candidates(ws, rules)
        for key in rules.include:
            seeds.setdefault(key, choices[key][0])
            if seeds[key] not in choices[key]:
                raise ValueError(f"{key}: roll again to select an allowed value.")
        for key, value in seeds.items():
            if concept_pools.banned(value, rules.bans(key)):
                raise ValueError(
                    f"{key}: {value} conflicts with an exclusion. Roll again."
                )
    return seeds, dict(
        appearance_requirements={
            k: seeds[k] for k in concept_pools.APPEARANCE if seeds.get(k)
        },
        identity_requirements={
            k: seeds[k] for k in concept_pools.IDENTITY if seeds.get(k)
        },
        do_not_include=dict(exclude=rules.exclude, global_exclude=rules.global_exclude),
    )


COLOR_SUBJECT = re.compile(
    r"\b(?:(?P<eye_color>eyes?|eyed|iris|irises)|"
    r"(?P<hair_color>hair|haired|locks|tresses|curls|braids))\b"
)


def color_segments(clause):
    head, *modifiers = re.split(
        r"\b(?:with|above|below|beneath|under|behind|over)\b", clause
    )
    # In "hair beneath a red hat is brown", red belongs to the hat and
    # "is brown" resumes the main subject. Keep each modifier separate.
    for modifier in modifiers:
        predicate = re.search(
            r"\b(?:is|are|was|were|looks?|appears?|turns?)\b", modifier
        )
        if predicate and not COLOR_SUBJECT.search(modifier, 0, predicate.start()):
            head += " " + modifier[predicate.start() :]
            modifier = modifier[: predicate.start()]
        yield modifier
    yield head


def color_phrases(text, key):
    for clause in re.split(r"[,.;!?\n]|\b(?:and|but|while)\b", text):
        for segment in color_segments(clause):
            # A modifier belongs to the noun it precedes, even if it is long
            # or hyphenated ("hair framing blue almond-shaped eyes").
            subjects = list(COLOR_SUBJECT.finditer(segment))
            start = 0
            for index, subject in enumerate(subjects):
                end = subject.end() if index + 1 < len(subjects) else len(segment)
                if subject.lastgroup == key:
                    yield segment[start:end]
                start = end


def excluded_term(result, constraints):
    bans = constraints["do_not_include"]
    if not bans["exclude"] and not bans["global_exclude"]:
        return None
    required = constraints["appearance_requirements"] | constraints.get(
        "identity_requirements", {}
    )
    fields = {
        "hair": {"hair_color", "hair_style"},
        "eyes": {"eye_color"},
        "body_signature": {"body_type"},
        "archetype": {"occupation_context"},
    }

    def strings(value, field=None):
        if isinstance(value, dict):
            for key, child in value.items():
                yield from strings(child, key)
        elif isinstance(value, list):
            for child in value:
                yield from strings(child, field)
        elif isinstance(value, str):
            yield field, value.casefold()

    for field, text in strings(result):
        for term in bans["global_exclude"]:
            if term.casefold() in text:
                return term
        for key, terms in bans["exclude"].items():
            if field in fields and key not in fields[field]:
                continue
            scoped = text
            if field not in fields and key in COLOR_SUBJECT.groupindex:
                scoped = "\n".join(color_phrases(text, key))
            elif field not in fields:
                for other, value in required.items():
                    if other != key:
                        scoped = scoped.replace(value.casefold(), " ")
            for term in terms:
                if term.casefold() in scoped:
                    return term
    return None


def validate_constraints(index, result, constraints):
    look = constraints["appearance_requirements"]
    if term := excluded_term(result, constraints):
        raise llm_provider.ProviderError(
            f"Pass {index} included excluded trait: {term}"
        )

    def require(text, keys):
        for key in keys:
            if key in look and look[key].casefold() not in text.casefold():
                raise llm_provider.ProviderError(
                    f"Pass {index} omitted required {key}: {look[key]}"
                )

    def check_colors(fields):
        require(fields["hair"], ("hair_color", "hair_style"))
        require(fields["eyes"], ("eye_color",))

    if index == 1:
        for pitch in result["concepts"]:
            check_colors(pitch)
            require(" ".join((pitch["pitch"], pitch["hair"], pitch["eyes"])), look)
    elif index == 2:
        profile = result["visual_profile"]
        check_colors(profile)
        require(profile["core_visual"], look)
        require(profile["body_signature"], ("body_type",))
    elif look:
        description = result["description"]
        start = description.upper().find("APPEARANCE")
        if start < 0:
            raise llm_provider.ProviderError("Pass 3 omitted the APPEARANCE section.")
        require(description[start:], look)


async def step(ws, cfg, index, request):
    route = cfg.routing
    provider_id = request.provider_id
    if not provider_id and request.profile is not None and index != 4:
        provider_id = cfg.llm_providers[request.profile].id
    if not provider_id:
        provider_id = (
            route.drafter_pass_4_provider_id
            if index == 4
            else route.drafter_pass_1_3_provider_id
        )
    existing = []
    seeds = request.seeds
    pinned = set(request.pinned_dimensions)
    if index < 4:
        seeds, constraints = constraint_context(ws, request)
        pinned.update(constraints["appearance_requirements"])
        pinned.update(constraints["identity_requirements"])
    context = dict(
        brief=request.brief,
        seeds=seeds,
        custom_twist=request.custom_twist,
        concept=request.concept,
        previous=request.card,
    )
    if index == 1:
        existing = [cards.traits(c) for _, c in cards.roster(cfg)]
        context["avoid"] = existing
        example = (
            concepts(existing, seeds, request.global_exclude)
            if ws.mock
            else concepts([], seeds)
        )
        if len(example["concepts"]) != 3:
            raise ValueError("Mock concept pool exhausted")
        if seeds or request.custom_twist:
            details = seeds.copy()
            if (
                constraints["appearance_requirements"]
                and "visual_palette" not in pinned
            ):
                details.pop("visual_palette", None)
            look = concept_pools.palette(details)
            for key in concept_pools.APPEARANCE:
                details.pop(key, None)
            for concept in example["concepts"]:
                concept["pitch"] = "\n".join(
                    filter(
                        None,
                        [
                            concept["pitch"],
                            look,
                            ", ".join(filter(None, details.values())),
                            request.custom_twist,
                        ],
                    )
                )
    elif index == 4:
        cards.Card.model_validate(request.card)
        data = request.card["data"]
        context.update(
            local_direction_note=request.local_direction_note,
            taste_rules=llm.preferences(
                cfg.preferences_path,
                data["name"],
                data.get("tags", []) + [data.get("genre", "")],
            )
            if request.use_taste_rules
            else [],
        )
        example = refinement_sample(request, data)
    else:
        prop = mock_prop(request.global_exclude) if ws.mock else "map"
        example = sample(index, request.concept, seeds, prop)
        if index == 2:
            context["milestones"] = example["escalation_profile"]["milestones"]
            context["interaction_tags"] = cards.INTERACTION_TAGS
    contract = llm.schema(example)

    def exact(keys, count):
        target = contract
        for key in keys:
            target = target["properties"][key]
        target.update(minItems=count, maxItems=count)

    if index == 1:
        exact(["concepts"], 3)
    elif index == 2:
        exact(["escalation_profile", "milestones"], 7)
        for key, count in (("limits", 2), ("special_actions", 2), ("need_pool", 3)):
            exact(["relationship_profile", key], count)
        fields = contract["properties"]["relationship_profile"]["properties"]
        fields["preferences"].update(minItems=4, maxItems=6)
        fields["need_pool"]["items"]["properties"]["boost_tags"]["items"]["enum"] = cards.INTERACTION_TAGS
        limits = fields["limits"]["items"]["properties"]
        limits["severity"]["enum"] = ["soft", "firm"]
        limits["condition"]["enum"] = ["always", "pre_threshold", "public"]
    elif index == 3:
        exact(["alternate_greetings"], 2)
        exact(["character_book", "entries"], 5)
    else:
        for key, count in [
            ("story_arc", 4),
            ("unlock_behaviors", 7),
            ("alternate_greetings", 2),
        ]:
            if key in example:
                exact([key], count)
        if "tier_actions" in example:
            for tier_key in example["tier_actions"]:
                contract["properties"]["tier_actions"]["properties"][tier_key].update(
                    minItems=4, maxItems=5
                )
        if "wardrobe_profile" in example:
            wp = contract["properties"]["wardrobe_profile"]["properties"]
            wp["outfits"].update(minItems=3, maxItems=4)
            wp["lingerie"].update(minItems=3, maxItems=4)
        for key in ("likes_triggers", "dislikes_triggers"):
            if key in example:
                contract["properties"][key].update(minItems=3, maxItems=4)
    pass1_task = (
        "Fuse the wildcard traits and optional twist into three distinct adult character pitches. "
        "Honor all pinned seed traits even if pitches share them (e.g. hair, age, setting), "
        "always use three unique names not in the existing roster, and vary all unpinned traits."
        if pinned
        else "Fuse the wildcard traits and optional twist into three distinct adult character pitches. Honor locks and avoid roster names, hair, eyes and archetypes."
    )
    task = [
        "",
        pass1_task,
        "Build profiles. Explicit ethnicity, stable body signature, outfits, triggers. Use the provided milestone labels and ids. "
        "Create a SFW adventure relationship with distinct stable IDs, temperament and preference scores from -100 to 100, "
        "4–6 preferences (at least two hidden, importance 0–100), two limits, two special actions each requiring "
        "a tier from 2 to 7 and positive trust or comfort, and three needs boosted by the supplied interaction_tags. "
        "Use tiers 1–7 and gate values 0–100.",
        "Write distinctive prose with {{pick::one::two}} variations in both alternative openings. Include five keyword lore entries covering locations, props and NPCs.",
        PASS_4_SYSTEM_PROMPT if ws.mock else pass4_system_prompt(ws.mock),
    ][index]
    if index < 4:
        context["constraints"] = constraints
        task += (
            " Treat constraints as hard requirements. Honor identity_requirements and reproduce every "
            "appearance_requirements value verbatim, even when shared. MUST AVOID / DO NOT INCLUDE "
            "global_exclude terms anywhere. Apply each do_not_include.exclude list to its own trait "
            "throughout appearance, setting, occupation, personality, wardrobe, and openings. "
            "In prose, label colors explicitly as '<hair_color> hair' and '<eye_color> eyes'. "
            "These rules override the twist. "
        ) + {
            1: "Each pitch must include hair_color and hair_style in hair, eye_color in eyes, and remaining look details in pitch.",
            2: "Put all look details in visual_profile.core_visual, body_type in body_signature, hair_color and hair_style in hair, and eye_color in eyes.",
            3: "Put all look details in the APPEARANCE section of description.",
        }[index]
    prompt = json.dumps(context, ensure_ascii=False)

    async def execute(provider):
        result = (
            example
            if ws.mock
            else await llm_provider.complete_json(provider, task, prompt, contract)
        )
        validate(index, result, existing, pinned)
        if index < 4:
            validate_constraints(index, result, constraints)
        return result

    result, meta = await llm_provider.routed(cfg, provider_id, execute)
    if index == 1:
        return {**result, **meta}
    if index == 4:
        return dict(proposed_changes=diff(request.card, result), **meta)
    card = deepcopy(request.card) or cards.blank(request.concept["name"])
    data = card["data"]
    if index == 2:
        p = result["escalation_profile"]
        for milestone, ratio in zip(p["milestones"], cards.SCALE, strict=True):
            milestone["at"] = round(p["threshold_points"] * ratio / 100)
        data["extensions"].update(result)
        if seeds:
            data["extensions"]["concept_seeds"] = seeds
            genre = seeds.get("genre_setting", "").strip()
            if genre:
                data["tags"] = [genre]
        if (
            request.include
            or request.exclude
            or request.global_exclude
            or request.pins
            or request.locked
        ):
            data["extensions"]["constraints_summary"] = dict(
                include=request.roll_request().include, **constraints["do_not_include"]
            )
    else:
        data.update(result)
    cards.Card.model_validate(card)
    return dict(card=cards.canonical(card), **meta)


PASS_4_PRESETS = [
    dict(
        id="deep_overhaul",
        label="Deep Character Overhaul",
        text=(
            "Elevate this initial draft into a vivid, high-craft character card with distinct voice, "
            "sensory atmosphere, rich wardrobe, sharp two-gear pacing, and a detailed lorebook entry."
        ),
    ),
    dict(
        id="bold_unfiltered",
        label="Bold & Unfiltered",
        text=(
            "Make her candid, witty, and unapologetically direct with zero clichés—sharp banter, "
            "high energy, and fearless momentum once the threshold turns."
        ),
    ),
    dict(
        id="slow_burn_assertive",
        label="Slow-Burn Assertive",
        text=(
            "Sharpen the opening banter into witty, high-voltage psychological tension, then flip decisively "
            "into commanding, proactive initiative with zero hesitation once she decides to act."
        ),
    ),
    dict(
        id="playful_power",
        label="Playful / Power-Dynamic",
        text=(
            "Lean into teasing banter, playful defiance, and push-pull power dynamics—challenging {{user}} "
            "until she either takes charge or dares them to match her intensity."
        ),
    ),
    dict(
        id="unconventional_stakes",
        label="Unconventional / High-Stakes",
        text=(
            "Amplify unconventional motivations, high-stakes tension, and bold risk-taking—layered motives, "
            "unpredictable turns, and decisive upper-tier escalation."
        ),
    ),
]


def pass4_presets(mock: bool = False) -> list[dict]:
    if not mock:
        override = local_prompts().get("pass4_presets")
        if (
            isinstance(override, list)
            and override
            and all(
                isinstance(p, dict) and p.get("id") and p.get("label") and p.get("text")
                for p in override
            )
        ):
            return override
    return PASS_4_PRESETS


class BatchRequest(TraitRequest):
    count: int = Field(default=3, ge=1, le=20)
    preset_ids: list[str] | None = None
    chip_mode: Literal["all", "base_plus_random"] = "base_plus_random"
    custom_note: str = ""
    use_taste_rules: bool = True
    pass_1_3_provider_id: str | None = None
    pass_4_provider_id: str | None = None
    wardrobe_source: Literal["llm", "catalog"] = "llm"
    wardrobe_categories: list[str] = []
    wardrobe_collection_ids: list[int] = []
    wardrobe_outfit_count: int = Field(default=5, ge=1, le=25)
    wardrobe_lingerie_count: int = Field(default=5, ge=1, le=25)
    run_portrait: bool = True
    face_count: int = Field(default=3, ge=1, le=6)
    outfit_preview_count: int = Field(default=3, ge=0, le=6)
    outfit_preview_mode: Literal["during_batch", "after_face_pick"] = "during_batch"
    run_grader: bool = True
    grader_turns: int = Field(default=8, ge=1, le=24)
    grader_persona: str = (
        "Be witty and patient. Notice details. Give the character space."
    )

    @property
    def batch_looks(self):
        if not self.run_portrait or self.outfit_preview_mode == "after_face_pick":
            return 0
        if self.wardrobe_source == "catalog":
            return min(self.outfit_preview_count, self.wardrobe_outfit_count)
        return self.outfit_preview_count


def apply_changes(card: dict, changes: list[dict]) -> dict:
    updated = deepcopy(card)
    for change in changes:
        parts = change["path"].split(".")
        target = updated
        for part in parts[:-1]:
            if isinstance(target, list):
                target = target[int(part)]
            else:
                target = target.setdefault(part, {})
        last = parts[-1]
        if isinstance(target, list):
            target[int(last)] = deepcopy(change["after"])
        else:
            target[last] = deepcopy(change["after"])
    return updated


def choose_batch_directives(
    preset_ids: list[str],
    chip_mode: str,
    custom_note: str,
    index: int,
    flavor_order: list[str],
    presets: list[dict] | None = None,
) -> tuple[str, list[str]]:
    catalog = presets if presets is not None else PASS_4_PRESETS
    pmap = {p["id"]: p for p in catalog}
    valid = [pid for pid in preset_ids if pid in pmap]
    if not valid:
        return custom_note.strip(), []
    if chip_mode == "all":
        chosen = valid
    else:
        base = valid[0]
        extras = [pid for pid in flavor_order if pid != base and pid in valid]
        chosen = [base]
        if extras:
            chosen.append(extras[index % len(extras)])
    parts = [pmap[pid]["text"] for pid in chosen]
    if custom_note.strip():
        parts.append(custom_note.strip())
    return "\n".join(parts), [pmap[pid]["label"] for pid in chosen]


def commit_card(cfg, card: dict, raw_portrait: bytes | None) -> dict:
    data = cards.canonical(deepcopy(card))
    key = data["data"]["name"]
    with LOCK:
        dest = cards.avatar(cfg, data)
        if dest.exists() or cards.child(cfg.cards_dir, key + ".json").exists():
            raise HTTPException(409, f"Character '{key}' already exists")
        if raw_portrait is None:
            from io import BytesIO
            from PIL import Image

            buf = BytesIO()
            Image.new("RGB", (896, 1152), "#222632").save(buf, "PNG")
            raw_portrait = buf.getvalue()
        png = cards.embed(raw_portrait, data)
        cards.save(cfg, key, data, True)
        try:
            atomic(dest, png)
        except Exception:
            cards.child(cfg.cards_dir, key + ".json").unlink(missing_ok=True)
            raise
    return data


def _is_unused_name(cfg, name: str) -> bool:
    try:
        safe_name = cards.safe(name)
    except HTTPException:
        return False
    if cards.child(cfg.cards_dir, safe_name + ".json").exists():
        return False
    if cards.child(cfg.st_chars_dir, safe_name + ".png").exists():
        return False
    return True


def batch_total_steps(request: BatchRequest) -> int:
    per_char = (
        4
        + (request.face_count if request.run_portrait else 0)
        + request.batch_looks
        + (request.grader_turns + 1 if request.run_grader else 0)
    )
    return request.count * per_char


async def batch_generate(ws, cfg, request: BatchRequest, job: dict) -> dict:
    per_char = batch_total_steps(request) // request.count
    items: list[dict] = []
    skipped = [
        label
        for label, enabled in (
            ("Portrait", request.run_portrait),
            ("Lookbook", not request.run_portrait or request.batch_looks),
            ("Grade", request.run_grader),
        )
        if not enabled
    ]
    job.update(
        items=items,
        requested=request.count,
        skipped=skipped,
        roster_id=cards.roster_id(cfg),
    )
    collections = []
    if request.wardrobe_source == "catalog":
        collections = wardrobe.matching_ids(
            cfg, request.wardrobe_collection_ids, request.wardrobe_categories
        )
        random.shuffle(collections)
    prev_seeds: dict[str, str] = {}
    catalog = pass4_presets(ws.mock)
    pmap = {p["id"]: p for p in catalog}
    active_ids = (
        [pid for pid in request.preset_ids if pid in pmap]
        if request.preset_ids is not None
        else [p["id"] for p in catalog]
    )
    base_id = active_ids[0] if active_ids else ""
    flavor_pool = [pid for pid in active_ids if pid != base_id]
    random.shuffle(flavor_pool)
    roll_request = request.roll_request()
    choices = concept_pools.candidates(ws, roll_request)
    pin_orders = {dim: choices[dim] for dim in roll_request.include}
    for order in pin_orders.values():
        random.shuffle(order)
    pinned_dims = list(pin_orders.keys())
    started = datetime.now(timezone.utc).isoformat()
    cancelled = False

    def save_snapshot(status="running"):
        snapshot = dict(
            batch_id=job["job_id"],
            job_id=job["job_id"],
            roster_id=job["roster_id"],
            status=status,
            started=started,
            updated=datetime.now(timezone.utc).isoformat(),
            requested=request.count,
            cancelled=cancelled,
            skipped=skipped,
            logs=job["logs"],
            items=items,
        )
        batches.persist(ws, snapshot)
        return snapshot

    async def stage(label, detail):
        job.update(stage=label, position=idx + 1, character=char_name)
        prefix = f"{char_name} · " if char_name else ""
        job["logs"].append(f"{label_prefix} {prefix}{detail}")
        if ws.mock:
            # Let the demo UI observe the otherwise synchronous mock passes.
            await asyncio.sleep(0.1)

    save_snapshot()
    for idx in range(request.count):
        if job.get("cancel"):
            cancelled = True
            job["logs"].append(f"Batch stopped by user after {idx}/{request.count} characters")
            break

        char_start_step = idx * per_char
        char_t0 = time.perf_counter()
        label_prefix = f"[{idx + 1}/{request.count}]"
        char_name = ""
        saved = False
        saved_at = None
        collection = None
        chip_labels: list[str] = []
        try:
            # Roll fresh wildcard seeds; for any dimension with pins, cycle evenly across the pinned choices
            await stage("Seeds", "Rolling wildcard seeds…")
            char_locked = {
                dim: order[idx % len(order)] for dim, order in pin_orders.items()
            }
            roll_res = concept_pools.roll(
                ws,
                roll_request.model_copy(
                    update=dict(locked=char_locked, previous=prev_seeds)
                ),
                cfg=cfg,
            )
            seeds = roll_res["rolls"][0]["seeds"]
            prev_seeds = seeds
            draft_request = Draft(
                seeds=seeds,
                pinned_dimensions=pinned_dims,
                include=pin_orders,
                exclude=request.exclude,
                global_exclude=request.global_exclude,
                custom_twist=request.custom_twist,
                provider_id=request.pass_1_3_provider_id,
            )
            await stage("Concept", "Pass 1: pitching concepts…")

            # Pass 1 — retry once if all 3 pitched names somehow collide on disk
            chosen_concept = None
            for _attempt in range(2):
                p1 = await step(
                    ws,
                    cfg,
                    1,
                    draft_request,
                )
                candidates = [
                    c for c in p1["concepts"] if _is_unused_name(cfg, c["name"])
                ]
                if candidates:
                    chosen_concept = random.choice(candidates)
                    break
            if not chosen_concept:
                raise ValueError("All pitched character names already exist in roster")

            char_name = chosen_concept["name"]
            job["current"] = char_start_step + 1
            await stage("Profiles", "Pass 2: profiles…")

            # Pass 2 — Visual & Escalation profiles
            p2 = await step(
                ws,
                cfg,
                2,
                draft_request.model_copy(update=dict(concept=chosen_concept)),
            )
            card = p2["card"]
            job["current"] = char_start_step + 2
            await stage("Prose", "Pass 3: prose & openings…")

            # Pass 3 — Prose, Greetings & Lorebook
            p3 = await step(
                ws,
                cfg,
                3,
                draft_request.model_copy(update=dict(concept=chosen_concept, card=card)),
            )
            card = p3["card"]
            job["current"] = char_start_step + 3

            if collections:
                sample = wardrobe.sample_wardrobe(
                    cfg,
                    collection_ids=[collections[idx % len(collections)]],
                    outfit_count=request.wardrobe_outfit_count,
                    lingerie_count=request.wardrobe_lingerie_count,
                )
                collection = dict(
                    id=sample["collection_id"],
                    name=sample["collection_name"],
                    category=sample["category"],
                )
                card["data"]["extensions"]["wardrobe_profile"] = sample[
                    "wardrobe_profile"
                ]

            # Pass 4 — Gemma Deep Refinement with selected chip directives
            direction_note, chip_labels = choose_batch_directives(
                active_ids,
                request.chip_mode,
                request.custom_note,
                idx,
                flavor_pool,
                catalog,
            )
            await stage(
                "Pass 4", f"Pass 4: deep refinement ({', '.join(chip_labels) or 'custom'})…"
            )
            p4 = await step(
                ws,
                cfg,
                4,
                Draft(
                    card=card,
                    provider_id=request.pass_4_provider_id,
                    global_exclude=request.global_exclude if ws.mock else [],
                    local_direction_note=direction_note,
                    use_taste_rules=request.use_taste_rules,
                ),
            )
            # Batch applies proposals automatically. Keep the approved Pass 3
            # value whenever refinement would bring an excluded trait back.
            _, constraints = constraint_context(ws, draft_request)
            changes = []
            for change in p4["proposed_changes"]:
                path = change["path"]
                if collection and path.startswith("data.extensions.wardrobe_profile"):
                    continue
                if excluded_term(change["after"], constraints):
                    job["logs"].append(f"{label_prefix} Skipped {path} due to an exclusion")
                    continue
                changes.append(change)
            card = apply_changes(card, changes)
            # Ensure avatar filename matches character name cleanly
            card["data"]["name"] = char_name
            cards.visual(card)["avatar_file"] = char_name + ".png"
            job["current"] = char_start_step + 4

            def commit(raw):
                nonlocal saved_at, saved
                saved_at = datetime.now(timezone.utc).isoformat()
                commit_card(cfg, card, raw)
                saved = True

            lookbook_error = None
            if request.run_portrait:
                await casting.generate_faces(
                    ws,
                    cfg,
                    char_name,
                    casting.Faces(count=request.face_count),
                    job,
                    new_card=card,
                    commit=commit,
                )
                size = len(card["data"]["extensions"]["wardrobe_profile"]["outfits"])
                ids = list(range(min(size, request.batch_looks)))
                if ids:
                    try:
                        await casting.generate_outfit_previews(
                            ws, cfg, char_name, ids, job
                        )
                    except Exception as exc:
                        # The card and avatar are saved. Grading can proceed independently.
                        detail = str(exc)[:400] or type(exc).__name__
                        lookbook_error = f"Lookbook incomplete: {detail}"
                        job["logs"].append(
                            f"{label_prefix} {char_name} · {lookbook_error}"
                        )
                job["current"] = char_start_step + 4 + request.face_count + request.batch_looks
            else:
                commit(None)
            lint_warnings = cards.lint(cfg, cards.read(cfg, char_name))

            # Playtest & score evaluation
            overall = None
            scores = None
            run_id = None
            if request.run_grader:
                await stage(
                    "Grade", f"Playtesting & grading ({request.grader_turns} turns)…"
                )
                run_id = await llm.grade(
                    ws,
                    cfg,
                    char_name,
                    llm.Scenario(
                        characters=[char_name],
                        persona=request.grader_persona,
                        turns=request.grader_turns,
                        greeting=0,
                    ),
                    job,
                )
                report = json.loads(
                    cards.child(ws.data / "grader_runs", cards.safe(run_id) + ".json").read_bytes()
                )
                overall = report["overall"]
                scores = report["scores"]

            job["current"] = (idx + 1) * per_char
            elapsed_sec = round(time.perf_counter() - char_t0, 1)
            entry = dict(
                status="completed",
                saved_at=saved_at,
                name=char_name,
                archetype=chosen_concept.get("archetype", ""),
                pitch=chosen_concept.get("pitch", ""),
                chips=chip_labels,
                seeds=seeds,
                wardrobe_collection=collection,
                requested_looks=request.outfit_preview_count,
                overall=overall,
                scores=scores,
                run_id=run_id,
                lint=len(lint_warnings),
                elapsed_sec=elapsed_sec,
                error=lookbook_error,
            )
            items.append(entry)
            score_txt = f"score {overall}" if overall is not None else "ungraded"
            job["logs"].append(
                f"{label_prefix} {char_name} · done ({score_txt}, {elapsed_sec}s)"
            )
        except Exception as exc:
            elapsed_sec = round(time.perf_counter() - char_t0, 1)
            err = str(exc)[:400] or type(exc).__name__
            items.append(
                dict(
                    status="failed",
                    saved=saved,
                    saved_at=saved_at if saved else None,
                    name=char_name or f"Character #{idx + 1}",
                    archetype=chosen_concept.get("archetype", "") if saved else "",
                    pitch=chosen_concept.get("pitch", "") if saved else "",
                    chips=chip_labels,
                    seeds={},
                    wardrobe_collection=collection,
                    requested_looks=request.outfit_preview_count,
                    overall=None,
                    scores=None,
                    run_id=None,
                    lint=0,
                    elapsed_sec=elapsed_sec,
                    error=err,
                )
            )
            job["current"] = (idx + 1) * per_char
            job["logs"].append(
                f"{label_prefix} {char_name or 'Character'} · failed: {err}"
            )
        save_snapshot()

    return save_snapshot("cancelled" if cancelled else "completed")
