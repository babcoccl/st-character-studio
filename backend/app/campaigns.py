"""Story blueprints and read-only projections of solo cards into Director assets."""

import io
import json
import random
import re
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from fastapi import HTTPException
from PIL import Image, ImageDraw
from pydantic import BaseModel, Field

from . import cards, comfy, config, llm, wardrobe
from .config import LOCK, atomic
from .services import llm_provider

DIRECTOR = (
    "Write an ensemble scene in third person, present tense. Direct only the cast on stage. "
    "Give each a distinct voice. Never write {{user}}'s dialogue or decide their actions."
)
REMINDER = (
    "Stay in the active chapter until the player advances. Preserve continuity, respond "
    "with fresh dialogue instead of echoing {{user}}, and leave their choices open."
)


class Lore(BaseModel):
    id: str
    name: str
    keys: list[str]
    content: str


class Role(BaseModel):
    id: str = Field(min_length=1)
    title: str
    archetype_hint: str = ""
    story_function: str = ""
    entry_chapter: int = Field(default=1, ge=1, le=6)
    cast_character: str | None = None
    tie_in_hook: str = ""
    wardrobe_collection_id: int | None = Field(default=None, gt=0)


class Pair(BaseModel):
    id: str = Field(min_length=1)
    role_a: str
    role_b: str
    label: str
    tension: str


class Chapter(BaseModel):
    id: str = Field(min_length=1)
    number: int
    title: str
    location: str = ""
    active_roles: list[str] = []
    objective: str = ""
    beats: list[str] = []
    exit_condition: str = ""
    heat_policy: str = "slow_burn"
    chapter_lore: list[Lore] = []
    opening_scene: str = ""


class Blueprint(BaseModel):
    title: str = Field(default="Untitled campaign", min_length=1)
    genre: str = ""
    tone: str = ""
    premise: str = ""
    director_rules: str = DIRECTOR
    cover_prompt: str = ""
    world_lore: list[Lore] = []
    roles: list[Role] = Field(default=[], max_length=5)
    pair_dynamics: list[Pair] = []
    chapters: list[Chapter] = Field(default=[], max_length=6)


def now():
    return datetime.now(timezone.utc).isoformat()


def campaign_path(cfg, slug):
    if (
        not isinstance(slug, str)
        or not re.fullmatch(r"[\w-]+", slug)
        or slug.lower().endswith("_director")
    ):
        raise HTTPException(400, "Invalid campaign ID")
    if cfg.campaigns_dir.resolve() == cfg.cards_dir.resolve():
        raise ValueError("Choose a separate campaigns directory in Settings")
    return cards.child(cfg.campaigns_dir, cards.safe(slug) + ".json")


def cover_path(ws, cfg, slug):
    root = ws.data / "campaigns"
    default = root if ws.mock else Path(config.DEFAULTS["CARDS_DIR"]) / "campaigns"
    folder = cfg.campaigns_dir.resolve()
    if folder != default.resolve():
        namespace = sha256(folder.as_uri().encode()).hexdigest()[:24]
        root = cards.child(cards.child(root, ".folders"), namespace)
    return cards.child(cards.child(root, slug), "cover.png")


def read_campaign(cfg, slug):
    path = campaign_path(cfg, slug)
    if not path.is_file():
        raise HTTPException(404, "Campaign not found")
    story = json.loads(path.read_bytes())
    if not isinstance(story, dict) or story.get("id") != slug:
        raise HTTPException(404, "Campaign not found")
    return story


def list_campaigns(cfg):
    rows = []
    for path in cfg.campaigns_dir.glob("*.json"):
        if path.stem.lower().endswith("_director"):
            continue
        try:
            story = read_campaign(cfg, path.stem)
            cast = [r["cast_character"] for r in story["roles"] if r["cast_character"]]
            rows.append(
                dict(
                    id=story["id"],
                    title=story["title"],
                    updated=story["updated"],
                    cover_file=story["cover_file"],
                    cast=cast,
                    cast_count=len(cast),
                    chapter_count=len(story["chapters"]),
                    compiled=bool(story["last_compiled"]),
                )
            )
        except (ValueError, KeyError, TypeError, HTTPException, OSError):
            continue
    return sorted(rows, key=lambda row: row["updated"], reverse=True)


def validate_links(story):
    for key in ("roles", "chapters", "pair_dynamics"):
        if len({item["id"] for item in story[key]}) != len(story[key]):
            raise ValueError(f"Duplicate IDs in {key}")
    roles = {role["id"] for role in story["roles"]}
    for n, chapter in enumerate(story["chapters"], 1):
        chapter["number"] = n
        if not roles.issuperset(chapter["active_roles"]):
            raise ValueError("Unknown active role")
    for pair in story["pair_dynamics"]:
        members = {pair["role_a"], pair["role_b"]}
        if len(members) != 2 or not members <= roles:
            raise ValueError("Choose two different roles for each pair")


def create_campaign(cfg, body):
    slug = body.get("id")
    if not slug:
        title = Blueprint.model_validate(body).title
        slug = re.sub(r"[^\w-]+", "_", title).strip("_").lower()
        if slug.endswith("_director"):
            slug += "_campaign"
    with LOCK:
        if campaign_path(cfg, slug).exists():
            raise HTTPException(409, "Campaign ID already exists")
        return save_campaign(cfg, slug, body)


def save_campaign(cfg, slug, campaign):
    with LOCK:
        path = campaign_path(cfg, slug)
        old = read_campaign(cfg, slug) if path.exists() else {}
        if not old and campaign.get("updated"):
            raise HTTPException(409, "Campaign was deleted")
        if old and campaign.get("updated", old["updated"]) != old["updated"]:
            raise HTTPException(409, "Campaign changed. Reload before saving.")
        story = Blueprint.model_validate(campaign).model_dump()
        validate_links(story)
        timestamp = now()
        story.update(
            id=slug,
            created=old.get("created", timestamp),
            updated=timestamp,
            last_compiled=None,
            cover_file=old.get("cover_file"),
        )
        atomic(path, story)
        return story


async def render_cover(ws, slug):
    cfg = ws.cfg
    story = read_campaign(cfg, slug)
    if not story["cover_prompt"].strip():
        raise ValueError("Enter a cover prompt")
    raw = await comfy.render(
        cfg,
        ws.mock,
        slug,
        "portrait",
        story["cover_prompt"],
        random.randrange(2**53),
        comfy.Render(),
        None,
    )
    with LOCK:
        if read_campaign(cfg, slug)["updated"] != story["updated"]:
            raise HTTPException(409, "Campaign changed during rendering")
        story.update(cover_file="cover.png", updated=now(), last_compiled=None)
        write_assets({cover_path(ws, cfg, slug): raw, campaign_path(cfg, slug): story})
        return story


def resolve_cast(cfg, story):
    cast = {}
    for role in story["roles"]:
        key = role["cast_character"]
        if not key:
            continue
        card = cards.read(cfg, key)
        cards.Card.model_validate(card)
        cards.avatar(cfg, card)
        data = card["data"]
        ext = data["extensions"]
        if role["wardrobe_collection_id"]:
            collection = wardrobe.get_collection(cfg, role["wardrobe_collection_id"])
            ext["wardrobe_profile"] = {
                k: collection[k] for k in cards.Wardrobe.model_fields
            }
        cast[role["id"]] = data
    if (
        len({data["name"].casefold() for data in cast.values()}) < 2
        or not story["chapters"]
    ):
        raise ValueError("Cast at least two different characters and add a chapter")
    return cast


def voice(data):
    pace = data["extensions"]["escalation_profile"]
    return " ".join(
        filter(
            None,
            [
                pace.get("archetype"),
                data.get("voice"),
                data.get("personality"),
                data.get("description", "")[:450],
                data.get("mes_example", "")[:180],
            ],
        )
    ).strip()


def ensemble(story, cast):
    roles = []
    for role in story["roles"]:
        if role["id"] not in cast:
            continue
        data = cast[role["id"]]
        ext = data["extensions"]
        roles.append(
            dict(
                **role,
                character_name=data["name"],
                slug=cards.slug(role["cast_character"]),
                visual_profile=ext["visual_profile"],
                wardrobe_profile=ext["wardrobe_profile"],
                escalation_profile=ext["escalation_profile"],
                relationship_profile=ext["relationship_profile"],
            )
        )
    chapters = [
        {**ch, "active_roles": [key for key in ch["active_roles"] if key in cast]}
        for ch in story["chapters"]
    ]
    pairs = [
        p for p in story["pair_dynamics"] if p["role_a"] in cast and p["role_b"] in cast
    ]
    return dict(
        id=story["id"],
        title=story["title"],
        roles=roles,
        chapters=chapters,
        pair_dynamics=pairs,
    )


def world_info(story, manifest, cast, dynamics):
    entries = {}

    def add(comment, keys, content, constant=False):
        uid = len(entries)
        entries[str(uid)] = dict(
            uid=uid,
            key=list(dict.fromkeys(k.strip() for k in keys if k.strip())),
            keysecondary=[],
            comment=comment,
            content=content,
            constant=constant,
            selective=False,
            selectiveLogic=0,
            order=10 if constant else 100,
            position=0,
            disable=False,
            depth=4,
            sticky=0,
            probability=100,
        )

    for lore in story["world_lore"]:
        add(lore["name"], lore["keys"], lore["content"])
    for role in manifest["roles"]:
        data = cast[role["id"]]
        v = role["visual_profile"]
        keys = [
            data["name"].split()[0],
            v["full_name"],
            data["name"],
            *v.get("aliases", []),
        ]
        outfit = comfy.signature_outfit({"data": data})
        content = "\n".join(
            filter(
                None,
                [
                    f"{v['full_name']} — {role['title']}",
                    v["core_visual"],
                    v.get("body_signature"),
                    voice(data),
                    "Signature look: " + outfit,
                    role["escalation_profile"].get("takeover_style"),
                    role["tie_in_hook"],
                ],
            )
        )
        add("Cast · " + data["name"], keys, content)
    add("Cast Dynamics", [], dynamics, True)
    for chapter in manifest["chapters"]:
        for lore in chapter["chapter_lore"]:
            add(
                f"Chapter {chapter['number']} · {lore['name']}",
                lore["keys"],
                lore["content"],
            )
    return {"entries": entries}


def v2_content(value):
    """Strip V3-only metadata from imported profile fields and authored lore."""
    if isinstance(value, dict):
        return {
            k: v2_content(v) for k, v in value.items() if k not in ("use_regex", "ccv3")
        }
    if isinstance(value, list):
        return [v2_content(v) for v in value]
    if isinstance(value, str) and "@@" in value:
        return re.sub(r"(?m)^[ \t]*@@.*$", "", value).strip()
    return value


def director(story, manifest, cast, world_name):
    roster = "\n".join(
        f"{role['character_name']} — {role['title']}: {role['story_function']} {role['tie_in_hook']}"
        for role in manifest["roles"]
    )
    dynamics = "\n".join(
        f"{cast[p['role_a']]['name']} ↔ {cast[p['role_b']]['name']} ({p['label']}): {p['tension']}"
        for p in manifest["pair_dynamics"]
    )
    lore = "\n".join(
        f"{row['name']}: {v2_content(row['content'])}" for row in story["world_lore"]
    )
    guide = [
        "Start in chapter one. Keep future beats private. Follow the current chapter "
        "and wait for explicit player confirmation before advancing."
    ]
    for chapter in manifest["chapters"]:
        names = ", ".join(cast[key]["name"] for key in chapter["active_roles"])
        guide.append(
            f"Chapter {chapter['number']} — {chapter['title']} at {chapter['location']}\n"
            f"On stage: {names or 'No cast'}. Pacing: {chapter['heat_policy'].replace('_', ' ')}\n"
            f"Objective: {chapter['objective']}\n"
            f"Beats: {' → '.join(chapter['beats'])}\n"
            f"Exit condition: {chapter['exit_condition']}"
        )
    description = "\n\n".join(
        [
            story["premise"],
            "Tone: " + story["tone"],
            "World\n" + lore,
            "Cast\n" + roster,
            "Pair dynamics\n" + dynamics,
            "\n\n".join(guide),
            "Director rules\n" + story["director_rules"],
        ]
    )
    data = dict(
        name=story["title"],
        description=description,
        personality="",
        scenario=story["premise"],
        first_mes=manifest["chapters"][0]["opening_scene"],
        mes_example="",
        creator_notes="",
        system_prompt="",
        alternate_greetings=[],
        creator="Character Studio",
        character_version="1",
        tags=[
            story["genre"],
            "Multi-Character",
            "Director",
            "Campaign",
            *[d["name"] for d in cast.values()],
        ],
        post_history_instructions=config.local_prompts().get("campaign_director_rules")
        or REMINDER,
        extensions=dict(world=world_name, campaign_manifest=manifest),
    )
    card = dict(spec="chara_card_v2", spec_version="2.0", data=data)
    return v2_content(card), v2_content(world_info(story, manifest, cast, dynamics))


def placeholder():
    image = Image.new("RGB", (896, 1152), "#142036")
    pen = ImageDraw.Draw(image)
    pen.rectangle((42, 42, 854, 1110), outline="#ddb275", width=4)
    pen.ellipse((288, 260, 608, 580), fill="#ddb275")
    for y in range(493, 970, 32):
        pen.line((115, y, 781, y), fill="#426587", width=12)
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def write_assets(files):
    """Roll back earlier replacements when a later destination is locked."""
    previous = {}
    try:
        for path, content in files.items():
            old = path.read_bytes() if path.exists() else None
            if content is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, content)
            previous[path] = old
    except Exception:
        for path, old in previous.items():
            if old is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, old)
        raise


def export_paths(cfg, slug, title):
    try:
        filename = cards.safe(title)
    except HTTPException:
        filename = cards.safe(slug)
    return {
        "card_json_path": cards.child(cfg.campaigns_dir, slug + "_Director.json"),
        "card_png_path": cards.child(cfg.st_chars_dir, filename + ".png"),
        "world_json_path": cards.child(cfg.st_worlds_dir, slug + "_World.json"),
    }


def receipt_path(cfg, slug):
    return cards.child(cards.child(cfg.campaigns_dir, ".exports"), slug + ".json")


def check_exports(cfg, slug, paths):
    # A matching filename alone never grants ownership of a solo avatar.
    png = paths.get("card_png_path")
    if png and any(cards.avatar(cfg, card) == png for _, card in cards.roster(cfg)):
        raise HTTPException(
            409, f"Campaign filename is reserved by a solo character: {png}"
        )
    receipt = receipt_path(cfg, slug)
    last = json.loads(receipt.read_bytes()) if receipt.exists() else {}
    hashes = last.get("hashes", {})
    for path in paths.values():
        if (
            path.exists()
            and hashes.get(str(path)) != sha256(path.read_bytes()).hexdigest()
        ):
            raise HTTPException(
                409, f"Export would replace an unrelated or edited file: {path}"
            )
    return last


def delete_campaign(cfg, slug, remove_exports=False, *, cover=None):
    with LOCK:
        read_campaign(cfg, slug)
        receipt = receipt_path(cfg, slug)
        files = {}
        if receipt.exists():
            title = json.loads(receipt.read_bytes())["title"]
            paths = export_paths(cfg, slug, title)
            if not remove_exports:
                paths = {"card_json_path": paths["card_json_path"]}
            check_exports(cfg, slug, paths)
            files.update(dict.fromkeys(paths.values()))
            files[receipt] = None
        if cover is not None:
            files[cover] = None
        files[campaign_path(cfg, slug)] = None
        write_assets(files)


def compile_campaign(ws, cfg, slug):
    with LOCK:
        story = read_campaign(cfg, slug)
        cast = resolve_cast(cfg, story)
        manifest = ensemble(story, cast)
        paths = export_paths(cfg, slug, story["title"])
        last = check_exports(cfg, slug, paths)
        card, world = director(story, manifest, cast, paths["world_json_path"].stem)
        warnings = []
        cover = cover_path(ws, cfg, slug)
        if not cover.is_file():
            warnings.append("Using placeholder cover")
        if not card["data"]["first_mes"]:
            warnings.append("Chapter one has no opening scene")
        if len(cast) < len(story["roles"]):
            warnings.append("Uncast roles and their dynamics were omitted")
        png = cards.embed(
            cover.read_bytes() if cover.is_file() else placeholder(), card, v2_only=True
        )
        files = {
            paths["card_json_path"]: json.dumps(
                card, ensure_ascii=False, indent=2
            ).encode(),
            paths["card_png_path"]: png,
            paths["world_json_path"]: json.dumps(
                world, ensure_ascii=False, indent=2
            ).encode(),
        }
        hashes = {
            str(path): sha256(content).hexdigest() for path, content in files.items()
        }
        if last and last["title"] != story["title"]:
            old_png = export_paths(cfg, slug, last["title"])["card_png_path"]
            if old_png not in files and str(old_png) in last["hashes"]:
                check_exports(cfg, slug, {"card_png_path": old_png})
                files[old_png] = None
        story["updated"] = story["last_compiled"] = now()
        write_assets(
            {
                **files,
                receipt_path(cfg, slug): dict(title=story["title"], hashes=hashes),
                campaign_path(cfg, slug): story,
            }
        )
        return dict(
            **{k: str(v) for k, v in paths.items()},
            cast_count=len(cast),
            chapter_count=len(story["chapters"]),
            lore_entry_count=len(world["entries"]),
            warnings=warnings,
            description=card["data"]["description"],
            last_compiled=story["last_compiled"],
        )


class Brief(BaseModel):
    concept_brief: str = Field(min_length=1)
    genre: str
    chapter_count: int = Field(ge=3, le=6)
    role_count: int = Field(ge=2, le=5)
    provider_id: str | None = None


async def generate(ws, cfg, provider_id, task, context, example, counts=()):
    schema = llm.schema(example)
    for key in counts:
        count = len(example[key])
        schema["properties"][key].update(minItems=count, maxItems=count)
    prompt = json.dumps(context, ensure_ascii=False)

    async def run(provider):
        if ws.mock:
            return example
        return await llm_provider.complete_json(provider, task, prompt, schema)

    result, _ = await llm_provider.routed(cfg, provider_id, run)
    return result


def mock_slots(count):
    roles = []
    for title, hint, function in [
        (
            "The Keeper",
            "Methodical historian",
            "Protect the logbook until its seal is authenticated.",
        ),
        ("The Scout", "Restless explorer", "Find the route before the tide turns."),
        (
            "The Witness",
            "Skeptical observer",
            "Question the account of the missing crew.",
        ),
        ("The Envoy", "Diplomatic mediator", "Seek a truce between rival crews."),
        ("The Pilot", "Practical navigator", "Bring the expedition safely home."),
    ][:count]:
        roles.append(
            dict(
                id=f"role_{len(roles) + 1}",
                title=title,
                archetype_hint=hint,
                story_function=function,
                entry_chapter=1,
            )
        )
    pairs = [
        dict(
            id=f"pair_{i}",
            role_a="role_1",
            role_b=role["id"],
            label="Guarded alliance",
            tension=f"The Keeper needs {role['title']}'s help but withholds the last page.",
        )
        for i, role in enumerate(roles[1:], 2)
    ]
    return dict(roles=roles, pair_dynamics=pairs)


def mock_chapters(count, roles):
    chapters = []
    for n, place in enumerate(
        ["Harbor", "Signal tower", "Observatory", "Sea caves", "Breakwater", "Archive"][
            :count
        ],
        1,
    ):
        chapters.append(
            dict(
                id=f"ch_{n}",
                number=n,
                title=f"The {place}",
                location=place,
                active_roles=[r["id"] for r in roles if r["entry_chapter"] <= n],
                objective=f"Trace the missing expedition at the {place.lower()}.",
                beats=[
                    f"Reach the {place.lower()}",
                    "Compare the journal with the chart",
                    "Decide who carries the original",
                ],
                exit_condition="The crew agrees on the next destination."
                if n < count
                else "The lost crew is found.",
                heat_policy="slow_burn",
                chapter_lore=[
                    dict(
                        id=f"site_{n}",
                        name=place,
                        keys=[place],
                        content=f"A brass plaque marks the expedition's last visit to the {place.lower()}.",
                    )
                ],
            )
        )
    return dict(chapters=chapters)


async def draft_outline(ws, request):
    cfg = ws.cfg
    provider = request.provider_id or cfg.routing.drafter_pass_1_3_provider_id
    context = request.model_dump(exclude={"provider_id"})
    story = await generate(
        ws,
        cfg,
        provider,
        "Plan a family-friendly ensemble mystery or adventure in the requested genre. "
        "Keep the world cast-agnostic. Write a concise title, premise involving {{user}}, "
        "tone, cinematic poster prompt and keyword lore with stable IDs.",
        context,
        dict(
            title="The Lost Expedition",
            premise=request.concept_brief,
            tone="Curious, suspenseful and hopeful",
            cover_prompt="A lighthouse above a foggy harbor, cinematic poster, indigo and amber",
            world_lore=[
                dict(
                    id="journal",
                    name="Expedition journal",
                    keys=["journal", "logbook"],
                    content="The final entry is written in a different hand.",
                )
            ],
        ),
    )
    slots = await generate(
        ws,
        cfg,
        provider,
        "Create exactly role_count abstract roles for this story, with unique IDs and no cast names. "
        "Give each a motive and entry chapter between one and chapter_count. "
        "Include at least two leads in chapter one. Write pair tensions referencing role IDs.",
        {**context, **story},
        mock_slots(request.role_count),
        ("roles",),
    )
    if sum(role["entry_chapter"] == 1 for role in slots["roles"]) < 2:
        raise ValueError("Outline requires two leads in chapter one")
    plan = await generate(
        ws,
        cfg,
        provider,
        "Plan exactly chapter_count sequential chapters with unique IDs. Keep roles abstract. Use their exact IDs "
        "in active_roles, starting on their entry_chapter. Write distinct objectives, actionable beats, "
        "specific exit conditions, pacing (slow_burn, steady or high_stakes) and keyword lore.",
        {**context, **story, **slots},
        mock_chapters(request.chapter_count, slots["roles"]),
        ("chapters",),
    )
    result = Blueprint(genre=request.genre, **story, **slots, **plan).model_dump()
    validate_links(result)
    if not result["pair_dynamics"] or any(
        next(
            (
                c["number"]
                for c in result["chapters"]
                if role["id"] in c["active_roles"]
            ),
            None,
        )
        != role["entry_chapter"]
        for role in result["roles"]
    ):
        raise ValueError("Outline has missing dynamics or inconsistent role entrances")
    return result


def mock_integration(story, cast, refine):
    chapter = story["chapters"][0]
    lines = [
        f"Fog rolls over the {chapter['location'].lower()}. A bell breaks the silence."
    ]
    hooks = {}
    for role in story["roles"]:
        key = role["id"]
        if key not in cast:
            continue
        data = cast[key]
        name = data["name"]
        archetype = (
            data["extensions"]["escalation_profile"].get("archetype")
            or role["archetype_hint"]
        )
        hooks[key] = (
            f"{name}, {archetype}, joins the search with one purpose: {role['story_function']}"
        )
        if key in chapter["active_roles"]:
            lines.append(
                f"{name} steps into the lantern light. “{role['story_function']}”"
            )
    lines.append(
        "A folded chart slips from the journal and lands at {{user}}'s feet. Fresh ink runs along its torn edge."
    )
    tensions = {}
    for pair in story["pair_dynamics"]:
        a, b = cast.get(pair["role_a"]), cast.get(pair["role_b"])
        if a and b:
            tensions[pair["id"]] = (
                f"{a['name']} tests every detail of {b['name']}'s account. "
                f"Their {pair['label'].lower()} hangs on a missing page."
            )
    result = dict(opening_scene="\n\n".join(lines), hooks=hooks, tensions=tensions)
    if refine:
        result["opening_scene"] = "The bell strikes midnight. " + (
            chapter["opening_scene"] or result["opening_scene"]
        )
        for role in story["roles"]:
            if role["id"] in hooks:
                hooks[role["id"]] = (
                    role["tie_in_hook"] or hooks[role["id"]]
                ) + " Time is running short."
        for pair in story["pair_dynamics"]:
            if pair["id"] in tensions:
                tensions[pair["id"]] = (
                    pair["tension"] + " A shared clue could bridge the divide."
                )
        result["beats"] = {
            c["id"]: [beat + " before the bell rings again" for beat in c["beats"]]
            or [c["objective"]]
            for c in story["chapters"]
        }
    return result


async def cast_pass(ws, slug, *, refine=False, provider_id=None):
    cfg = ws.cfg
    story = read_campaign(cfg, slug)
    cast = resolve_cast(cfg, story)
    if not any(key in cast for key in story["chapters"][0]["active_roles"]):
        raise ValueError("Choose at least one active cast member in chapter one")
    profiles = {
        key: dict(
            name=data["name"],
            bio=data["description"],
            voice=voice(data),
            escalation_profile=data["extensions"]["escalation_profile"],
            relationship_profile=data["extensions"]["relationship_profile"],
        )
        for key, data in cast.items()
    }
    prompts = config.local_prompts()
    if refine:
        provider_id = cfg.routing.drafter_pass_4_provider_id
        task = prompts.get("campaign_pass4_prompt") or (
            "Polish this family-friendly campaign. Sharpen each beat, role hook and pair tension. "
            "Elevate the opening while preserving the established plot and voices."
        )
    else:
        provider_id = provider_id or cfg.routing.drafter_pass_1_3_provider_id
        task = prompts.get("campaign_tiein_prompt") or (
            "Connect each cast member's personality and motives to their role with an individual hook. "
            "Adapt pair tensions using both names and voices. Write a vivid family-friendly opening scene "
            "with dialogue from only the active chapter one cast. Leave {{user}} free to act."
        )
    result = await generate(
        ws,
        cfg,
        provider_id,
        task,
        dict(story=story, cast=profiles),
        mock_integration(story, cast, refine),
    )
    revised = Blueprint.model_validate(story).model_dump()
    revised["chapters"][0]["opening_scene"] = result["opening_scene"]
    for role in revised["roles"]:
        if role["id"] in cast:
            role["tie_in_hook"] = result["hooks"][role["id"]]
    for pair in revised["pair_dynamics"]:
        if pair["id"] in result["tensions"]:
            pair["tension"] = result["tensions"][pair["id"]]
    if refine:
        for chapter in revised["chapters"]:
            chapter["beats"] = result["beats"][chapter["id"]]
        return {"before": story, "after": {**story, **revised}}
    return save_campaign(cfg, slug, {**story, **revised})
