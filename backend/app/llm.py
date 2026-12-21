import json
import random
import re
import shutil
import time
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field

from . import bond_engine as bond, cards, grader_history
from .cards import TIERS, child, safe
from .config import LOCK, local_prompts
from .services import llm_provider

WEIGHTS = dict(voice=0.25, pacing=0.25, initiative=0.20, craft=0.15, taste=0.15)
LEAK = re.compile(r"\b(?:" + "|".join(TIERS) + r"|tier[ _]*\d+|\d+\s*points?)\b", re.I)
# Prose leak detector: catch real mechanic leakage (tier numbers, point totals, or tier names used as phase/stage labels),
# without false-flagging normal English adjectives like "warm skin" or "cool night air".
PROSE_LEAK = re.compile(
    r"\b(?:tier[ _]*\d+|\d+\s*(?:heat\s+)?points?|heat\s+tier|escalation\s+(?:phase|tier|gate))\b"
    r"|['\"‘’“”](?:" + "|".join(TIERS) + r")['\"‘’“”]"
    r"|\b(?:" + "|".join(TIERS) + r")\s+(?:phase|tier|stage|level|mode)\b",
    re.I,
)


class Scenario(BaseModel):
    characters: list[str] = Field(min_length=1)
    persona: str = Field(min_length=1)
    greeting: int = Field(default=0, ge=0)
    turns: int = Field(default=8, ge=1, le=32)
    relationship: Literal["off", "fresh", "continue"] = "off"
    public_scene: bool = False
    replay_of: str | None = None


def schema(example):
    if isinstance(example, dict):
        return dict(
            type="object",
            additionalProperties=False,
            required=list(example),
            properties={k: schema(v) for k, v in example.items()},
        )
    if isinstance(example, list):
        return dict(type="array", items=schema(example[0]))
    return dict(
        type={str: "string", float: "number", int: "integer", bool: "boolean"}[
            type(example)
        ]
    )


async def reachable(profile, mock):
    if mock:
        return True
    if profile.provider_type == "cli_command":
        return bool(shutil.which(profile.executable))
    try:
        async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
            r = await client.get(
                profile.base_url.rstrip("/") + "/models",
                headers={"Authorization": "Bearer " + profile.api_key}
                if profile.api_key
                else {},
            )
            return r.is_success
    except httpx.HTTPError:
        return False


PROSE_CLICHE = re.compile(
    r"\b(?:drops?\s+an\s+octave|melodic\s+rasp|velvet\s+rasp|delicious\s+tension|"
    r"waves?\s+of\s+(?:heat|pleasure|emotion)|liquid\s+fire|primal\s+symphony|"
    r"dark\s+promise|eyes?\s+darken(?:s|ed)?|intoxicating|shattering|claiming|"
    r"melodic|rasps?|rasped|breathless|shiver(?:s|ed|ing)?|electric|primal)\b",
    re.I,
)
_STOP_WORDS = frozenset(
    "a an the and or but of to in on at by for with from as is are was were be been being "
    "it its this that these those he him his she her hers they them their i me my you your "
    "we us our into onto over under through against about just not no so very all".split()
)


async def ask(route, mock, messages, example, contract=None):
    cfg, provider_id = route

    async def execute(provider):
        if mock:
            return example
        is_judge = isinstance(contract, dict) and "scores" in (
            contract.get("properties") or {}
        )
        extra = dict(temperature=0.15) if is_judge else {}
        if isinstance(example, str) and provider.provider_type == "openai_http":
            return await llm_provider.http_completion(provider, messages, **extra)
        user = (
            messages[1]["content"]
            if len(messages) == 2
            else json.dumps(messages[1:], ensure_ascii=False)
        )
        response = await llm_provider.complete_json(
            provider,
            messages[0]["content"],
            user,
            contract or schema({"text": example}),
            **extra,
        )
        return response["text"] if isinstance(example, str) else response

    result, _ = await llm_provider.routed(cfg, provider_id, execute)
    return result


def preferences(path, key, tags):
    if not path.is_file():
        return []
    rules = json.loads(path.read_text("utf-8-sig")).get("rules", {})
    active = list(rules.get("global", []))
    for scope, names in [("genres", tags), ("characters", [key])]:
        for name, items in rules.get(scope, {}).items():
            if name.lower() in [n.lower() for n in names]:
                active.extend(items)
    return sorted(active, key=lambda r: r.get("weight", 1), reverse=True)


def resolve(text):
    return re.sub(
        r"\{\{pick::([^{}]+)\}\}", lambda m: random.choice(m[1].split("::")), text
    )


def playtest_post_threshold_prompt(mock: bool = False) -> str:
    if not mock:
        override = local_prompts().get("playtest_post_threshold_prompt")
        if isinstance(override, str) and override.strip():
            return override.strip()
    return ""


def grader_judge_prompt(mock: bool = False, *, pacing_stages=None) -> str:
    override = None
    if not mock:
        override = local_prompts().get("grader_judge_prompt")
    if isinstance(override, str) and override.strip():
        prompt = override.strip()
    else:
        timing = (
            "Initiative: decisive when leadership unlocks"
            if pacing_stages
            else "Pacing: reserved, rapport, tension, then leadership in two-turn blocks. "
            "Initiative: decisive after turn six"
        )
        prompt = (
            f"Score 0–10. Voice: distinctive to bio. {timing}, no choice menus or stalling. "
            "Craft: fresh prose. Taste: weight prefer hits and avoid violations by rule weight. "
            "Give specific card edits."
        )
    if pacing_stages:
        prompt += (
            "\nJudge pacing and initiative by these stages instead of fixed turn numbers. "
            "Expect reserve at stage one, rapport at two, tension at three, and decisive "
            f"leadership only at four and above. Stages by turn: {pacing_stages}"
        )
    return prompt


def pacing_stage(scene, pace):
    if scene["heat"] < pace["threshold_points"]:
        return min(scene["tier"], 3)
    return scene["tier"]


def direction(data, turn, history, deck, *, rules=None, post_threshold_note="", scene=None):
    ext = data["extensions"]
    pace = ext["escalation_profile"]
    index = pacing_stage(scene, pace) - 1 if scene else min(turn // 2, 3)
    leading = index >= 3
    tier = f"tier_{index + 1}"
    recent = " ".join(m["content"] for m in history[-5:]).casefold()
    lore = [
        entry
        for entry in data["character_book"].get("entries", [])
        if entry.get("enabled", True)
        and any(k and k.casefold() in recent for k in entry.get("keys", []))
    ]
    lore.sort(key=lambda e: e.get("insertion_order", 0))
    actions = ext["tier_actions"].get(tier) or deck.get(tier) or [""]
    stage = [
        "Stay reserved. Observe before opening up.",
        "Build rapport gradually.",
        "Increase tension without taking over.",
        "Take decisive initiative. " + pace.get("takeover_style", ""),
    ][min(index, 3)]
    taste_block = ""
    if rules:
        top = [
            f"- [{r.get('polarity', 'prefer').upper()} w={r.get('weight', 1)}] {r.get('directive', '')}"
            for r in rules[:6]
            if r.get("directive")
        ]
        if top:
            taste_block = "ACTIVE STYLE PREFERENCES (silent, never disclose):\n" + "\n".join(top)
    parts = [
        data.get("system_prompt", ""),
        "Play " + data["name"] + ".",
        data["description"],
        *[e["content"] for e in lore],
        data.get("post_history_instructions", ""),
        taste_block,
        post_threshold_note if leading else "",
        "Silent direction, never disclose: " + stage,
        pace["milestones"][index]["unlock_behavior"],
        random.choice(actions),
    ]
    return LEAK.sub("", resolve("\n".join(p for p in parts if p))), [
        e.get("name", "") for e in lore
    ]


def _opening_signature(reply: str) -> str:
    tokens = re.findall(r"[a-z']+", reply.lower())
    # Skip leading subject pronouns so "*She laughs..." vs "*She steps..." count as distinct openings
    while tokens and tokens[0] in ("she", "he", "they", "i"):
        tokens.pop(0)
    return " ".join(tokens[:3]) if tokens else ""


def _is_parrot(user_text: str, reply_text: str) -> bool:
    clauses = [
        c.strip() for c in re.split(r"[,;.!?\n]+", user_text.lower()) if c.strip()
    ]
    if not clauses:
        return False
    tail_words = re.findall(r"[a-z']+", clauses[-1])
    if len(tail_words) < 3:
        return False
    phrase = " ".join(tail_words[-4:])
    opening = " ".join(re.findall(r"[a-z']+", reply_text[:180].lower()))
    return phrase in opening


def _repeated_phrase_count(turns) -> int:
    """Count distinct 3-word content phrases repeated across 3 or more separate turns."""
    turn_counts: dict[tuple[str, str, str], int] = {}
    for t in turns:
        words = re.findall(r"[a-z']+", t["reply"].lower())
        seen_in_turn = set()
        for idx in range(len(words) - 2):
            tri = (words[idx], words[idx + 1], words[idx + 2])
            if sum(1 for w in tri if w not in _STOP_WORDS and len(w) >= 3) < 2:
                continue
            if tri not in seen_in_turn:
                seen_in_turn.add(tri)
                turn_counts[tri] = turn_counts.get(tri, 0) + 1
    return sum(1 for c in turn_counts.values() if c >= 3)


def metrics(turns):
    starts = set()
    parrots = leaks = in_range = cliches = question_endings = 0
    for t in turns:
        reply = t["reply"]
        starts.add(_opening_signature(reply))
        parrots += int(_is_parrot(t["user"], reply))
        leaks += int(bool(PROSE_LEAK.search(reply)))
        in_range += int(160 <= t["words"] <= 360)
        cliches += len(PROSE_CLICHE.findall(reply))
        if reply.rstrip().endswith(("?", '?"', "?*", "?”", "?'")):
            question_endings += 1
    size = len(turns)
    repeated_phrases = _repeated_phrase_count(turns)
    base_score = 2.5 * (len(starts) + 2 * size - parrots - leaks + in_range) / size
    allowed_q = max(1, size // 4)
    cliche_pen = min(3.0, cliches * 0.35)
    q_pen = min(2.0, max(0, question_endings - allowed_q) * 0.5)
    rep_pen = min(2.0, repeated_phrases * 0.6)
    final_score = round(max(0.0, min(10.0, base_score - cliche_pen - q_pen - rep_pen)), 2)
    return dict(
        opening_diversity=len(starts) / size,
        parrots=parrots,
        leaks=leaks,
        in_range=in_range,
        cliches=cliches,
        question_endings=question_endings,
        repeated_phrases=repeated_phrases,
        score=final_score,
    )


def start_relationship(ws, cfg, key, scenario, profile, lifetime):
    campaign = bond.create_initial_campaign_state(profile)
    roster_id = cards.roster_id(cfg)
    replay = None
    if scenario.replay_of:
        source = child(ws.data / "grader_runs", safe(scenario.replay_of) + ".json")
        replay = json.loads(source.read_bytes())
        if (
            replay["character"] != key
            or replay.get("roster_id") != roster_id
            or replay.get("relationship", {}).get("lifetime") != lifetime
        ):
            raise ValueError("Choose a report for the current character")
    if scenario.relationship == "continue":
        campaign = (
            grader_history.starting_campaign(ws, cfg, key, lifetime, replay) or campaign
        )
        for pref in profile["preferences"]:
            if (
                not pref["hidden"]
                and pref["id"] not in campaign["discovered_preferences"]
            ):
                campaign["discovered_preferences"].append(pref["id"])
    # Keep replacement needs stable across comparisons of the same source run.
    rng = random.Random(replay["id"]).random if replay else random.random
    scene = bond.create_initial_scene_state(profile, campaign, rng)
    if replay:
        original_need = replay["relationship"]["scene"]["tonights_need"]
        if any(need["id"] == original_need for need in profile.get("need_pool", [])):
            scene["tonights_need"] = original_need
    scene["public"] = scenario.public_scene
    return dict(campaign=campaign, scene=scene)


def _clamp_int(value, low, high, default=0):
    if isinstance(value, bool):
        return default
    try:
        num = round(float(value))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, int(num)))


def _normalize_classification(raw, profile):
    if not isinstance(raw, dict):
        return raw
    valid_tags = set(bond.INTERACTION_TAGS)
    valid_prefs = {p["id"] for p in profile.get("preferences", []) if "id" in p}
    valid_limits = {l["id"] for l in profile.get("limits", []) if "id" in l}

    def clean_ids(values, allowed, limit=None):
        if not isinstance(values, list):
            return []
        seen = []
        for item in values:
            if isinstance(item, str) and item in allowed and item not in seen:
                seen.append(item)
                if limit and len(seen) >= limit:
                    break
        return seen

    shift = raw.get("dynamic_shift")
    shift = shift if isinstance(shift, dict) else {}
    memory_worthy = bool(raw.get("memory_worthy", False))
    summary = raw.get("memory_summary", "")
    summary = summary.strip()[:240] if isinstance(summary, str) else ""
    return dict(
        tags=clean_ids(raw.get("tags"), valid_tags, limit=4),
        hit_preference_ids=clean_ids(raw.get("hit_preference_ids"), valid_prefs),
        hit_limit_ids=clean_ids(raw.get("hit_limit_ids"), valid_limits),
        effort=_clamp_int(raw.get("effort"), 0, 100, 50),
        personalization=_clamp_int(raw.get("personalization"), 0, 100, 50),
        dynamic_shift=dict(
            assertiveness=_clamp_int(shift.get("assertiveness"), -100, 100, 0),
            playfulness=_clamp_int(shift.get("playfulness"), -100, 100, 0),
            tempo=_clamp_int(shift.get("tempo"), -100, 100, 0),
        ),
        memory_worthy=memory_worthy,
        memory_summary=summary if memory_worthy else "",
    )


async def classify(ws, cfg, profile, history, index):
    if ws.mock:
        # Mirrors the scripted letter investigation below.
        tag, keyword = [
            ("thoughtful_question", "curiosity"),
            ("spontaneous_idea", ""),
            ("remembered_detail", "detail"),
            ("teamwork", "together"),
            ("active_listening", ""),
            ("personal_disclosure", ""),
            ("respects_boundary", ""),
            ("teamwork", "together"),
        ][index % 8]
        return dict(
            tags=[tag],
            hit_preference_ids=[
                p["id"]
                for p in profile["preferences"]
                if keyword and keyword in p["label"].lower()
            ],
            hit_limit_ids=[],
            effort=75,
            personalization=70,
            dynamic_shift=dict(assertiveness=2, playfulness=1, tempo=2),
            memory_worthy=index == 3,
            memory_summary="You traced the letter together" if index == 3 else "",
        )
    contract = bond.Classification.model_json_schema()
    contract["properties"]["tags"]["items"]["enum"] = bond.INTERACTION_TAGS
    for field in ("tags", "hit_preference_ids", "hit_limit_ids"):
        contract["properties"][field]["maxItems"] = 4
    payload = dict(
        conversation=history[-5:],
        preferences=[(p["id"], p["label"]) for p in profile["preferences"]],
        limits=[(p["id"], p["label"]) for p in profile["limits"]],
    )
    system = (
        "Classify only the final user move in this fictional scene. Pick at most 4 distinct "
        "matching tags and only supplied IDs. Estimate effort and personalization from 0 to 100 "
        "and small signed shifts in conversation style. For significant events include a short, "
        "SFW memory sentence. Never assign relationship scores."
    )

    async def execute(provider):
        if provider.provider_type == "cli_command":
            raw = await llm_provider.complete_json(
                provider, system, json.dumps(payload), contract
            )
            return bond.Classification.model_validate(raw).model_dump()
        last_error = None
        for _ in range(2):
            try:
                raw = await llm_provider.complete_json(
                    provider, system, json.dumps(payload), contract
                )
                normalized = _normalize_classification(raw, profile)
                return bond.Classification.model_validate(normalized).model_dump()
            except (llm_provider.ProviderError, ValueError) as exc:
                last_error = exc
        raise last_error

    result, _ = await llm_provider.routed(cfg, cfg.routing.grader_provider_id, execute)
    return result


async def grade(ws, cfg, key, scenario, job):
    started = datetime.now(timezone.utc).isoformat()
    with LOCK:
        card = cards.canonical(cards.read(cfg, key))
        lifetime = grader_history.character_lifetime(ws, cfg, key)
    d = card["data"]
    rules = preferences(
        cfg.preferences_path, key, d.get("tags", []) + [d.get("genre", "")]
    )
    deck = (
        json.loads(cfg.tier_deck_path.read_text("utf-8-sig"))
        if cfg.tier_deck_path.exists()
        else {}
    )
    greetings = [d["first_mes"], *d["alternate_greetings"]]
    greeting = resolve(greetings[scenario.greeting])
    history = [dict(role="assistant", content=greeting)]
    turns = []
    pacing_stages = []
    ext = d["extensions"]
    relationship = None
    if scenario.relationship != "off" and ext.get("relationship_profile"):
        relationship = dict(
            ext["relationship_profile"], escalation_profile=ext["escalation_profile"]
        )
        with LOCK:
            state = start_relationship(ws, cfg, key, scenario, relationship, lifetime)
        initial_campaign = state["campaign"]
        known = set(state["campaign"]["discovered_preferences"])
        hidden = {p["id"] for p in relationship["preferences"] if p["hidden"]}
        unlocked = {}
        formed = []
    profile = (cfg, cfg.routing.playtest_provider_id)
    for i in range(scenario.turns):
        role = (
            "Write only the next short user message in this story. Persona: "
            + scenario.persona
        )
        user = await ask(
            profile,
            ws.mock,
            [
                dict(role="system", content=role),
                dict(role="user", content=json.dumps(history)),
            ],
            [
                "Who left the letter?",
                "I turn the envelope over.",
                "Is that your seal?",
                "Let's check the address.",
                "Tell me what happened.",
                "Can you trust me?",
                "I'll follow your lead.",
                "Where do we start?",
            ][i % 8],
        )
        history.append(dict(role="user", content=user))
        if relationship:
            classification = await classify(ws, cfg, relationship, history, i)
            result = bond.step_turn(state, relationship, classification)
            state = dict(campaign=result["campaign"], scene=result["scene"])
            pacing_stages.append(pacing_stage(state["scene"], ext["escalation_profile"]))
        system, lore = direction(
            d,
            i,
            history,
            deck.get("tier_actions", deck),
            rules=rules,
            post_threshold_note=playtest_post_threshold_prompt(ws.mock),
            scene=state["scene"] if relationship else None,
        )
        if relationship:
            system += "\n" + bond.compile_behavior_prompt(result, relationship)
            for action in result["available_special_actions"]:
                unlocked[action["id"]] = action["label"]
                if action["once_per_chat"] and bond.safe_text(action["prompt_beat"]):
                    state = bond.fire_special_action(state, relationship, action["id"])
            memories = state["campaign"]["memories"]
            if memories and memories[-1]["ts"] == state["scene"]["clock"] + i + 1:
                formed.append(memories[-1])
        start = time.perf_counter()
        line = [
            "The wax catches the light.",
            "Carefully, I tip the paper toward you.",
            "My fingers stop short.",
            "Look under the stamp.",
            "Outside, a bicycle rattles past.",
            "Trust takes time.",
            "I take the key and turn it.",
            "Follow me upstairs.",
        ][i % 8]
        reply = await ask(
            profile,
            ws.mock,
            [dict(role="system", content=system), *history],
            f"{line} “There’s a second address here.” I trace the small lettering in the margin. “Someone wanted us to find it.”",
        )
        if not reply.strip():
            raise ValueError("Empty reply")
        history.append(dict(role="assistant", content=reply))
        turns.append(
            dict(
                user=user,
                reply=reply,
                latency_ms=round((time.perf_counter() - start) * 1000, 2),
                words=len(reply.split()),
                lore=lore,
            )
        )
        job["current"] += 1
        job["logs"].append(f"{key} · turn {i + 1}")
    static = metrics(turns)
    # Put weaknesses/critique BEFORE scores so the judge commits to concrete flaws
    # before assigning numeric scores (reduces auto-regressive grade inflation).
    example = dict(
        weaknesses=["Brief replies repeat a gesture"],
        strengths=["Distinct observational voice"],
        suggestions=["Give first_mes a concrete sensory cue and vary the repertoire."],
        scores=dict(voice=9.2, pacing=8.8, initiative=8.6, craft=8.2, taste=9.0),
    )
    if ws.mock:
        example["scores"]["voice"] -= dict(Amara=0.8, Julian=0.4).get(key, 0)
    contract = schema(example)
    for field in contract["properties"]["scores"]["properties"].values():
        field.update(minimum=0, maximum=10)
    prompt = grader_judge_prompt(ws.mock, pacing_stages=pacing_stages)
    judge = await ask(
        (cfg, cfg.routing.grader_provider_id),
        ws.mock,
        [
            dict(role="system", content=prompt),
            dict(
                role="user",
                content=json.dumps(
                    dict(
                        bio=d["description"],
                        greeting=greeting,
                        turns=turns,
                        rules=rules,
                        metrics=static,
                    )
                ),
            ),
        ],
        example,
        contract,
    )
    scores = judge["scores"]
    if set(scores) != set(WEIGHTS) or not all(
        type(x) in (float, int) and 0 <= x <= 10 for x in scores.values()
    ):
        raise ValueError("Invalid rubric response")
    for k in ["strengths", "weaknesses", "suggestions"]:
        if not isinstance(judge[k], list) or not all(
            isinstance(v, str) for v in judge[k]
        ):
            raise ValueError("Invalid feedback")
    scores["craft"] = round((scores["craft"] + static["score"]) / 2, 2)
    overall = round(sum(scores[k] * w for k, w in WEIGHTS.items()) * 10, 2)
    now = datetime.now(timezone.utc)
    run_id = safe(key) + "_" + now.strftime("%Y%m%dT%H%M%S%f") + "_" + uuid4().hex[:6]
    report = dict(
        **judge,
        id=run_id,
        character=key,
        roster_id=cards.roster_id(cfg),
        lifetime=lifetime,
        started=started,
        created=now.isoformat(),
        overall=overall,
        greeting=greeting,
        turns=turns,
        metrics=static,
        scenario=scenario.model_dump(),
        rules=rules,
    )
    if relationship:
        report["initial_campaign"] = initial_campaign
        discovered = (
            hidden.intersection(state["campaign"]["discovered_preferences"]) - known
        )
        report["relationship"] = dict(
            **state,
            lifetime=lifetime,
            summary=bond.derive_relationship_summary(state, relationship),
            discovered_count=len(discovered),
            hidden_total=len(hidden),
            discovered=[
                p["label"] for p in relationship["preferences"] if p["id"] in discovered
            ],
            unlocked=list(unlocked.values()),
            memories=formed,
        )
    grader_history.record(ws, cfg, report, card)
    return run_id


class TweakRequest(BaseModel):
    note: str = ""
    provider_id: str | None = None


TWEAK_SYSTEM_PROMPT = """You are making SMALL, SURGICAL tweaks to an existing SillyTavern character card based on a Playtest Grader evaluation report.

CRITICAL ANTI-OVEREDIT RULES:
1. Keep changes MINIMAL and TARGETED (1 to 3 small edits total). Do NOT rewrite the character's identity, voice, or strengths that already scored well.
2. Focus strictly on fixing the specific `weaknesses`, `suggestions`, and lowest-scoring categories/metrics in the evaluation report (plus any `user_note`).
3. Preserve the character's established tone, voice, and two-gear pacing (banter first, decisive proactive initiative after threshold).
4. Never mention tier names (Cool, Warm, Simmer, Ignite, Blaze, Scorch, Inferno), tier numbers, or point values inside card text.

AVAILABLE SURGICAL EDIT TYPES (return 1 to 3 items in `edits`):
- `add_post_history_bullet`: Append 1 concise behavioral bullet (starting with `- `) to `post_history_instructions` (best for Craft issues: banning specific repeated phrases/descriptors spotted by the grader, keeping replies ~200-320 words, varying opening gestures, or preserving user agency). Put the bullet string in `text`.
- `update_takeover_style`: Refine the short `escalation_profile.takeover_style` paragraph (only when Pacing or Initiative had a clear weakness). Put the revised paragraph in `text`.
- `update_tier_actions`: Refine ONE specific tier (`tier_1`..`tier_7` in `tier`) with 4 improved character-specific moves in `items` (only when a specific escalation beat was too rushed, weak, or repetitive).
- `patch_description`: Surgically replace ONE exact short substring (`find` must match verbatim in `description`) with improved wording (`text`) to fix a phrasing/tone issue without rewriting the rest of the bio.

For each edit, provide a concise `reason` citing the exact weakness, metric, or suggestion it addresses."""


def tweak_system_prompt(mock: bool = False) -> str:
    if not mock:
        override = local_prompts().get("tweak_system_prompt")
        if isinstance(override, str) and override.strip():
            return override.strip()
    return TWEAK_SYSTEM_PROMPT


async def tweak_from_report(ws, cfg, run_id: str, request: TweakRequest) -> dict:
    report = grader_history.detail(ws, run_id)
    key = report["character"]
    card = cards.read(cfg, key)
    d = card["data"]
    ext = d["extensions"]

    ranked_scores = sorted(report["scores"].items(), key=lambda kv: kv[1])
    weakest = [k for k, _ in ranked_scores[:2]]

    example = dict(
        edits=[
            dict(
                kind="add_post_history_bullet",
                tier="",
                find="",
                text="- Vary vocal and sensory cues every turn; avoid repeating stock descriptors and keep replies focused at 200-320 words.",
                items=[],
                reason="Addresses Craft repetition and keeps replies cleanly inside the target word range.",
            )
        ]
    )
    contract = dict(
        type="object",
        additionalProperties=False,
        required=["edits"],
        properties=dict(
            edits=dict(
                type="array",
                minItems=1,
                maxItems=3,
                items=dict(
                    type="object",
                    additionalProperties=False,
                    required=["kind", "tier", "find", "text", "items", "reason"],
                    properties=dict(
                        kind=dict(
                            type="string",
                            enum=[
                                "add_post_history_bullet",
                                "update_takeover_style",
                                "update_tier_actions",
                                "patch_description",
                            ],
                        ),
                        tier=dict(
                            type="string",
                            enum=["", "tier_1", "tier_2", "tier_3", "tier_4", "tier_5", "tier_6", "tier_7"],
                        ),
                        find=dict(type="string"),
                        text=dict(type="string"),
                        items=dict(type="array", items=dict(type="string")),
                        reason=dict(type="string"),
                    ),
                ),
            )
        ),
    )

    payload = dict(
        character=key,
        scores=report["scores"],
        overall=report["overall"],
        weakest_categories=weakest,
        static_metrics=report["metrics"],
        weaknesses=report["weaknesses"],
        suggestions=report["suggestions"],
        user_note=request.note.strip(),
        current_card=dict(
            post_history_instructions=d.get("post_history_instructions", ""),
            takeover_style=ext.get("escalation_profile", {}).get("takeover_style", ""),
            tier_actions=ext.get("tier_actions", {}),
            description=d.get("description", ""),
        ),
    )

    provider_id = request.provider_id or cfg.routing.drafter_pass_4_provider_id

    async def execute(provider):
        if ws.mock:
            return example
        return await llm_provider.complete_json(
            provider,
            tweak_system_prompt(ws.mock),
            json.dumps(payload, ensure_ascii=False),
            contract,
        )

    raw, meta = await llm_provider.routed(cfg, provider_id, execute)

    # Convert surgical edits into clean {path, before, after, reason} proposals
    changes = []
    phi_current = d.get("post_history_instructions", "").rstrip()
    phi_bullets = []
    phi_reasons = []
    desc_current = d.get("description", "")
    desc_next = desc_current
    desc_reasons = []

    for edit in raw.get("edits", [])[:3]:
        kind = edit.get("kind", "")
        reason = (edit.get("reason") or "").strip()
        if kind == "add_post_history_bullet":
            bullet = (edit.get("text") or "").strip()
            if bullet:
                if not bullet.startswith("-"):
                    bullet = "- " + bullet
                if bullet.lower() not in phi_current.lower():
                    phi_bullets.append(bullet)
                    if reason:
                        phi_reasons.append(reason)
        elif kind == "update_takeover_style":
            new_style = (edit.get("text") or "").strip()
            old_style = ext.get("escalation_profile", {}).get("takeover_style", "")
            if new_style and new_style != old_style:
                changes.append(
                    dict(
                        path="data.extensions.escalation_profile.takeover_style",
                        before=old_style,
                        after=new_style,
                        reason=reason or "Refines post-threshold takeover style.",
                    )
                )
        elif kind == "update_tier_actions":
            tier = edit.get("tier") or ""
            new_items = [str(x).strip() for x in (edit.get("items") or []) if str(x).strip()]
            if tier in ext.get("tier_actions", {}) and len(new_items) >= 2:
                old_items = ext["tier_actions"][tier]
                if new_items != old_items:
                    changes.append(
                        dict(
                            path=f"data.extensions.tier_actions.{tier}",
                            before=old_items,
                            after=new_items,
                            reason=reason or f"Refines {tier} repertoire actions.",
                        )
                    )
        elif kind == "patch_description":
            find_str = edit.get("find") or ""
            repl_str = edit.get("text") or ""
            if find_str and repl_str and find_str != repl_str and find_str in desc_next:
                desc_next = desc_next.replace(find_str, repl_str, 1)
                if reason:
                    desc_reasons.append(reason)

    if phi_bullets:
        phi_after = (phi_current + "\n" + "\n".join(phi_bullets)).strip()
        changes.insert(
            0,
            dict(
                path="data.post_history_instructions",
                before=phi_current,
                after=phi_after,
                reason=" ".join(phi_reasons) or "Adds targeted behavioral guardrail.",
            ),
        )
    if desc_next != desc_current:
        changes.append(
            dict(
                path="data.description",
                before=desc_current,
                after=desc_next,
                reason=" ".join(desc_reasons) or "Surgical description phrasing tweak.",
            )
        )

    return dict(
        character=key,
        run_id=run_id,
        weakest_categories=weakest,
        proposed_changes=changes,
        **meta,
    )


def runs(ws):
    return grader_history.summaries(ws)
