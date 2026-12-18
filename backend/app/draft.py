import json
from copy import deepcopy

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import cards, llm
from .services import llm_provider


class Draft(BaseModel):
    brief: str = ""
    seeds: dict[str, str] = {}
    custom_twist: str = ""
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


def concepts(existing):
    used = {v.lower() for c in existing for v in c.values()}
    options = []
    for name, hair, eyes, role in [
        ("Mira Vale", "silver", "violet", "Cartographer"),
        ("Orla Reed", "chestnut", "blue", "Archivist"),
        ("Tess Lane", "blonde", "gray", "Pilot"),
        ("Nora Ash", "raven", "teal", "Detective"),
        ("Ari West", "auburn", "green", "Architect"),
        ("Zoe Quinn", "sandy", "gold", "Botanist"),
    ]:
        if not used.intersection({name.lower(), hair, eyes, role.lower()}):
            options.append(
                dict(
                    name=name,
                    hair=hair,
                    eyes=eyes,
                    archetype=role,
                    pitch=f"A {role.lower()} looking for a lost city.",
                )
            )
    return dict(concepts=options[:3])


def sample(step, c):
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
        return dict(visual_profile=v, escalation_profile=pace)
    return dict(
        description=f"{name} is a determined {c['archetype'].lower()}. {c['pitch']}",
        creator_notes="Adventure mystery",
        first_mes="I roll out the map. “Do you see it?”",
        alternate_greetings=[
            "The {{pick::map::chart}} unfolds.",
            "A {{pick::bell::chime}} rings.",
        ],
        character_book=dict(
            name=name + "_Lorebook",
            entries=[
                lore_entry(i, place)
                for i, place in enumerate(
                    ["Station", "Compass", "Guide", "Harbor", "Archivist"]
                )
            ],
        ),
    )


def lore_entry(index, name):
    return dict(
        id=index,
        name=name,
        keys=[name.lower(), "map"],
        enabled=True,
        sticky=0,
        priority=5,
        insertion_order=index,
        content=f"The map bears a hidden reference to the {name.lower()}.",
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


def refinement_sample(request, data):
    out = {}
    if request.generate_tier_actions:
        out["tier_actions"] = {
            f"tier_{i}": [f"Point out clue {i} on the map"] for i in range(1, 8)
        }
    if request.generate_wardrobe_and_arc:
        out["wardrobe_profile"] = dict(
            outfits=[
                dict(top="Jacket", bottom="Jeans", footwear="Boots", vibe="Travel")
            ],
            lingerie=[dict(bra="Cotton", panties="Cotton")],
        )
        out["story_arc"] = [
            dict(act=i, title=t, goal="Find the next landmark")
            for i, t in enumerate(["Map", "Journey", "Ruin", "Home"], 1)
        ]
    if request.sharpen_takeover_and_pacing:
        out.update(
            takeover_style="Take the lead with one purposeful gesture and a precise observation.",
            likes_triggers=["Patient observation"],
            dislikes_triggers=["Dismissive interruptions"],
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
                "“You kept the {{pick::map::key}}?”",
            ],
        )
    if request.add_deep_flavor_lorebook:
        out["deep_lore"] = lore_entry(5, "Watermark")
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


def validate(index, result, existing):
    if index == 1:
        pitches = [Pitch.model_validate(c, strict=True) for c in result["concepts"]]
        for k in ("name", "hair", "eyes", "archetype"):
            values = {getattr(c, k).strip().casefold() for c in pitches}
            if len(values) != 3 or values.intersection(
                c[k].casefold() for c in existing
            ):
                raise llm_provider.ProviderError(
                    "Concept overlap on " + k + ". Try another direction."
                )
    else:
        {2: Profiles, 3: Openings, 4: Refinement}[index].model_validate(
            result, strict=True
        )
        if index == 2:
            try:
                cards.avatar_filename(result["visual_profile"]["avatar_file"])
            except HTTPException as exc:
                raise llm_provider.ProviderError(exc.detail) from exc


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
    context = dict(
        brief=request.brief,
        seeds=request.seeds,
        custom_twist=request.custom_twist,
        concept=request.concept,
        previous=request.card,
    )
    if index == 1:
        existing = [cards.traits(c) for _, c in cards.roster(cfg)]
        context["avoid"] = existing
        example = concepts(existing if ws.mock else [])
        if len(example["concepts"]) != 3:
            raise ValueError("Mock concept pool exhausted")
        if request.seeds or request.custom_twist:
            for concept in example["concepts"]:
                concept["pitch"] = " ".join(
                    filter(
                        None,
                        [
                            concept["pitch"],
                            ", ".join(request.seeds.values()),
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
        example = sample(index, request.concept)
        if index == 2:
            context["milestones"] = example["escalation_profile"]["milestones"]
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
    elif index == 3:
        exact(["alternate_greetings"], 2)
        exact(["character_book", "entries"], 5)
    else:
        for key, count in [("story_arc", 4), ("unlock_behaviors", 7)]:
            if key in example:
                exact([key], count)
    task = [
        "",
        "Fuse the wildcard traits and optional twist into three distinct adult character pitches. Honor locks and avoid roster names, hair, eyes and archetypes.",
        "Build profiles. Explicit ethnicity, stable body signature, outfits, triggers. Use the provided milestone labels and ids.",
        "Write distinctive prose with {{pick::one::two}} variations in both alternative openings. Include five keyword lore entries covering locations, props and NPCs.",
        "Refine only the fields specified by the schema. Follow the local direction note and weight the active taste rules. Preserve identity, distinctive voice, greeting macros and story continuity. Use specific actions and seven progressively stronger pacing beats. Deep lore is one new entry.",
    ][index]
    prompt = json.dumps(context, ensure_ascii=False)

    async def execute(provider):
        result = (
            example
            if ws.mock
            else await llm_provider.complete_json(provider, task, prompt, contract)
        )
        validate(index, result, existing)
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
        if request.seeds:
            data["extensions"]["concept_seeds"] = request.seeds
            genre = request.seeds.get("genre_setting", "").strip()
            if genre:
                data["tags"] = [genre]
    else:
        data.update(result)
    cards.Card.model_validate(card)
    return dict(card=cards.canonical(card), **meta)
