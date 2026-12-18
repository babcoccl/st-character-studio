import json
from copy import deepcopy

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import cards, llm


class Draft(BaseModel):
    brief: str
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
    if step == 3:
        return dict(
            description=f"{name} is a determined {c['archetype'].lower()}. {c['pitch']}",
            creator_notes="Adventure mystery",
            first_mes="I roll out the map. “Do you see it?”",
            alternate_greetings=[
                "The {{pick::map::chart}} unfolds.",
                "A {{pick::bell::chime}} rings.",
            ],
        )
    return dict(
        wardrobe_profile=dict(
            outfits=[
                dict(top="Jacket", bottom="Jeans", footwear="Boots", vibe="Travel")
            ],
            lingerie=[dict(bra="Cotton", panties="Cotton")],
        ),
        tier_actions={
            f"tier_{i}": [f"Point out clue {i} on the map"] for i in range(1, 8)
        },
        story_arc=[
            dict(act=i, title=t, goal="Find the next landmark")
            for i, t in enumerate(["Map", "Journey", "Ruin", "Home"], 1)
        ],
        character_book=dict(
            name=name + "_Lorebook",
            entries=[
                dict(
                    id=i,
                    name=f"Landmark {i}",
                    keys=["map", f"mark {i}"],
                    enabled=True,
                    sticky=0,
                    priority=5,
                    insertion_order=i,
                    content=f"Marker {i} points north.",
                )
                for i in range(6)
            ],
        ),
    )


async def step(ws, cfg, index, request):
    existing = [cards.traits(card) for _, card in cards.roster(cfg)]
    profile = cfg.profiles[
        request.profile if request.profile is not None else cfg.drafting
    ]
    example = (
        concepts(existing if ws.mock else [])
        if index == 1
        else sample(index, request.concept)
    )
    if index == 1 and len(example["concepts"]) < 3:
        raise ValueError("Mock concept pool exhausted")
    contract = llm.schema(example)
    targets = {
        1: ["concepts"],
        2: ["escalation_profile", "milestones"],
        3: ["alternate_greetings"],
        4: ["story_arc"],
    }[index]

    def exact(keys, count):
        target = contract
        for key in keys:
            target = target["properties"][key]
        target.update(minItems=count, maxItems=count)

    exact(targets, [0, 3, 7, 2, 4][index])
    if index == 4:
        exact(["character_book", "entries"], 6)
    task = [
        "",
        "Pitch 3 unique adult characters. Avoid all roster names, hair, eyes and archetypes.",
        "Build profiles. Explicit ethnicity, stable body signature, outfits, triggers. Use the provided milestone labels and ids.",
        "Write distinctive prose with {{pick::one::two}} variations in both alternative openings.",
        "Create a wardrobe, seven repertoires, four acts and six keyword lore entries.",
    ][index]
    context = dict(brief=request.brief, concept=request.concept, previous=request.card)
    if index == 1:
        context["avoid"] = existing
    if index == 2:
        context["milestones"] = example["escalation_profile"]["milestones"]
    result = await llm.ask(
        profile,
        ws.mock,
        [
            dict(role="system", content=task),
            dict(role="user", content=json.dumps(context)),
        ],
        example,
        contract,
    )
    if index == 1:
        for k in ("name", "hair", "eyes", "archetype"):
            values = {c[k].casefold() for c in result["concepts"]}
            if len(values) != 3 or values.intersection(
                c[k].casefold() for c in existing
            ):
                raise HTTPException(
                    422, "Concept overlap on " + k + ". Try another direction."
                )
        return result
    card = deepcopy(request.card) or cards.blank(request.concept["name"])
    data = card["data"]
    if index == 2:
        p = result["escalation_profile"]
        for milestone, ratio in zip(p["milestones"], cards.SCALE, strict=True):
            milestone["at"] = round(p["threshold_points"] * ratio / 100)
        data["extensions"].update(result)
    elif index == 3:
        data.update(result)
    else:
        data["character_book"] = result.pop("character_book")
        data["extensions"].update(result)
    cards.Card.model_validate(card)
    return cards.canonical(card)
