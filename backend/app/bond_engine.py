"""Pure one-on-one relationship simulation. Keep in sync with bond_engine.js."""

import json
import math
import random
import re
import unicodedata
from copy import deepcopy
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

BALANCE = json.loads(
    (
        Path(__file__).resolve().parents[2] / "packages/bond-engine/balance.json"
    ).read_bytes()
)
INTERACTION_TAGS = list(BALANCE["tags"])
Signed = Annotated[int, Field(ge=-100, le=100)]
Percent = Annotated[int, Field(ge=0, le=100)]


class DynamicShift(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    assertiveness: Signed
    playfulness: Signed
    tempo: Signed


class Classification(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    tags: list[str]
    hit_preference_ids: list[str]
    hit_limit_ids: list[str]
    effort: Percent
    personalization: Percent
    dynamic_shift: DynamicShift
    memory_worthy: bool
    memory_summary: str

    @field_validator("tags", "hit_preference_ids", "hit_limit_ids")
    @classmethod
    def distinct(cls, values, info):
        if len(set(values)) != len(values):
            raise ValueError("Duplicate classification entry")
        if info.field_name == "tags" and set(values).difference(INTERACTION_TAGS):
            raise ValueError("Unknown interaction tag")
        return values


def clamp(value, low=-100, high=100):
    return max(low, min(high, value))


def rounded(value):
    # Match JS Math.round, including negative ties.
    return math.floor(value * 1000 + 0.5) / 1000


def create_initial_campaign_state(profile):
    return dict(
        bond=dict(affection=0, trust=0, respect=0, comfort=0),
        familiarity=0,
        discovered_preferences=[
            p["id"] for p in profile.get("preferences", []) if not p.get("hidden")
        ],
        discovered_limits=[],
        memories=[],
    )


def create_initial_scene_state(profile, campaign_state, rng=random.random):
    pool = profile.get("need_pool", [])
    baseline = profile.get("escalation_profile", {}).get("baseline_buckets", {})
    return dict(
        heat=0,
        tier=1,
        turn=0,
        public=False,
        mood=dict(irritation=0, resentment=0, amusement=0, engagement=0),
        dynamics=dict(
            assertiveness=clamp(baseline.get("dynamic", 0)),
            playfulness=clamp(baseline.get("warmth", 0)),
            tempo=clamp(baseline.get("pace", 0)),
        ),
        satiation=[],
        fired_actions=[],
        need_hits=0,
        tonights_need=pool[int(rng() * len(pool))]["id"] if pool else None,
        clock=max((m["ts"] for m in campaign_state["memories"]), default=0),
    )


def available(state, profile):
    bond, scene = state["campaign"]["bond"], state["scene"]
    result = []
    for action in profile.get("special_actions", []):
        req = action.get("requires", {})
        if (
            not action.get("once_per_chat")
            or action["id"] not in scene["fired_actions"]
        ) and (
            scene["tier"] >= req.get("min_tier", 1)
            and bond["trust"] >= req.get("trust", -100)
            and bond["comfort"] >= req.get("comfort", -100)
            and scene["dynamics"]["playfulness"] >= req.get("playfulness", -100)
        ):
            result.append(action)
    return result


def fire_special_action(state, profile, action_id):
    if not any(a["id"] == action_id for a in available(state, profile)):
        raise ValueError("Action unavailable")
    scene = state["scene"].copy()
    scene["fired_actions"] = list(dict.fromkeys([*scene["fired_actions"], action_id]))
    return dict(campaign=state["campaign"], scene=scene)


def step_turn(state, profile, classification):
    turn = Classification.model_validate(classification)
    campaign, scene = deepcopy(state["campaign"]), deepcopy(state["scene"])
    bond, mood, dynamics = campaign["bond"], scene["mood"], scene["dynamics"]
    temperament = profile.get("temperament", {})
    delta = dict(heat=0)
    satiated, discovered = [], []
    boosts = next(
        (
            n["boost_tags"]
            for n in profile.get("need_pool", [])
            if n["id"] == scene["tonights_need"]
        ),
        [],
    )
    scene["turn"] += 1
    if set(boosts).intersection(turn.tags):
        scene["need_hits"] += 1
    for axis, shift in turn.dynamic_shift.model_dump().items():
        dynamics[axis] = clamp(dynamics[axis] + shift)
    for key in mood:
        mood[key] *= BALANCE["decay"][key]

    def add(effects, factor=1):
        for key, value in effects.items():
            delta[key] = delta.get(key, 0) + value * factor

    for tag in turn.tags:
        count = sum(tag in tags for tags in scene["satiation"])
        if count:
            satiated.append(tag)
        boost = BALANCE["needBoost"] if tag in boosts else 1
        add(BALANCE["tags"][tag], boost * BALANCE["satiation"][min(count, 3)])
    scene["satiation"] = [*scene["satiation"], turn.tags][-BALANCE["window"] :]

    def discover(item_id, known):
        if item_id not in known:
            known.append(item_id)
            discovered.append(item_id)
            campaign["familiarity"] = min(100, campaign["familiarity"] + 5)

    preference = 0
    for item in profile.get("preferences", []):
        if item["id"] not in turn.hit_preference_ids:
            continue
        discover(item["id"], campaign["discovered_preferences"])
        if scene["tier"] >= item.get("min_tier", 1):
            preference += item["score"] * item["importance"] / 10000
    preference = clamp(preference, -1, 1)
    add(dict(affection=4, comfort=3, heat=6), preference)
    if preference < 0:
        add(dict(irritation=8), -preference)
    pace = profile.get("escalation_profile", {})
    threshold = pace.get("threshold_points", 100)
    firm = None
    for limit in profile.get("limits", []):
        if limit["id"] not in turn.hit_limit_ids:
            continue
        if limit["condition"] == "public" and not scene["public"]:
            continue
        if limit["condition"] == "pre_threshold" and scene["heat"] >= threshold:
            continue
        discover(limit["id"], campaign["discovered_limits"])
        add(BALANCE["limits"][limit["severity"]])
        if limit["severity"] == "firm":
            firm = limit["label"]

    positive = (
        (0.6 + (turn.effort + turn.personalization) / 250)
        * (1 + temperament.get("openness", 0) / 400)
        * (1 + preference / 3)
    )
    negative = (1 + temperament.get("sensitivity", 0) / 200) * (
        1 - temperament.get("patience", 0) / 300
    )
    for key in mood:
        amount = delta.get(key, 0)
        factor = positive
        if key in ("irritation", "resentment"):
            factor = (
                1 + temperament.get("forgiveness", 0) / 200 if amount < 0 else negative
            )
        mood[key] = rounded(clamp(mood[key] + amount * factor, 0))
    conflict = max(0.4, 1 - mood["irritation"] / 100)
    trust_factor = max(0.25, 1 - mood["resentment"] / 100)
    heat_factor = clamp(
        0.55 + clamp(bond["comfort"], -50) / 250 + clamp(bond["trust"], -50) / 400,
        0.45,
        1.35,
    )
    gate = profile.get("bond_gate", {})
    ready = bond["comfort"] >= gate.get("threshold_comfort", 15) and bond[
        "trust"
    ] >= gate.get("threshold_trust", 10)
    tiers = [m["at"] for m in pace.get("milestones", [])] or [
        threshold * at / 100 for at in BALANCE["tiers"]
    ]
    gain = positive * conflict * heat_factor if delta["heat"] > 0 else negative
    brake = (
        0.75
        if not ready
        and delta["heat"] > 0
        and scene["heat"] + delta["heat"] * gain >= threshold
        else 1
    )
    scene["heat"] = rounded(
        clamp(scene["heat"] + delta["heat"] * gain * brake, 0, max(0, *tiers))
    )
    scene["tier"] = 1
    for at in tiers[1:]:
        if scene["heat"] < at:
            break
        scene["tier"] += 1
    impact = 0
    for key in bond:
        amount = delta.get(key, 0)
        factor = (
            positive * conflict * (trust_factor if key == "trust" else 1)
            if amount > 0
            else negative
        )
        updated = rounded(clamp(bond[key] + amount * factor))
        impact = max(impact, rounded(abs(updated - bond[key])))
        bond[key] = updated
    summary = turn.memory_summary.strip() or firm
    major = firm is not None or impact >= BALANCE["major"]
    if summary and (major or turn.memory_worthy):
        ts = scene["clock"] + scene["turn"]
        memories = campaign["memories"]
        memories.append(
            dict(
                id=f"memory_{ts}",
                summary=summary[:180],
                tag=turn.tags[0] if turn.tags else "generic_filler",
                turn=scene["turn"],
                impact_modifier=2 if major else 1,
                ts=ts,
            )
        )
        if len(memories) > 12:
            memories.pop(
                next(
                    (i for i, m in enumerate(memories) if m["impact_modifier"] == 1), 0
                )
            )
    result = dict(campaign=campaign, scene=scene)
    actions = available(result, profile)
    previous = available(state, profile)
    return dict(
        **result,
        satiated_tags=satiated,
        newly_discovered=discovered,
        available_special_actions=actions,
        newly_unlocked_actions=[a for a in actions if a not in previous],
    )


LEAK = re.compile(
    r"(?:^|[^a-z])(?:affection|trust|respect|comfort|familiarity|irritation|resentment|amusement|engagement|heat|assertiveness|playfulness|tempo|cool|warm|simmer|ignite|blaze|scorch|inferno|tiers?|scores?|points?)(?![a-z])",
    re.I,
)


def safe_text(text):
    clean = unicodedata.normalize("NFKC", text).strip()
    return (
        ""
        if LEAK.search(clean)
        or any(unicodedata.category(c).startswith("N") for c in clean)
        else clean
    )


def memories(campaign):
    ranked = sorted(
        campaign["memories"],
        key=lambda m: (m["impact_modifier"], m["ts"]),
        reverse=True,
    )
    return [text for m in ranked if (text := safe_text(m["summary"]))]


def derive_relationship_summary(state, profile):
    campaign, scene = state["campaign"], state["scene"]
    bond, mood, dynamics = campaign["bond"], scene["mood"], scene["dynamics"]
    affection, trust, comfort = bond["affection"], bond["trust"], bond["comfort"]
    irritation, resentment = mood["irritation"], mood["resentment"]
    playful = dynamics["playfulness"]
    rules = [
        (resentment >= 35 and affection >= 25, "Love-Hate Tension"),
        (resentment >= 30 or trust <= -15, "Fractured Trust"),
        (trust >= 35 and comfort >= 30 and playful >= 25, "Partners in Crime"),
        (trust >= 40 and comfort >= 35, "Close Confidants"),
        (bond["respect"] >= 25 and dynamics["assertiveness"] >= 20, "Friendly Rivals"),
        (affection >= 30 and scene["tier"] >= 3, "Magnetic Tension"),
        (playful >= 15 and affection >= 10, "Playful Sparks"),
        (comfort + trust >= 10, "Cautious Rapport"),
        (scene["turn"] > 0 or campaign["familiarity"] > 0, "Guarded Curiosity"),
        (True, "Strangers"),
    ]
    archetype = next(label for active, label in rules if active)
    badges = []
    if irritation >= 5:
        badges.append(
            "Irritated" if irritation >= 25 else "Slightly irritated (fading)"
        )
    if resentment >= 8:
        badges.append("Still hurt")
    if mood["amusement"] >= 8:
        badges.append("Amused")
    if mood["engagement"] >= 10:
        badges.append("Engaged")
    posture = "They are still sizing you up"
    if trust < 0 or comfort < 0:
        posture = "They keep their guard up"
    elif comfort >= 25 and trust >= 20:
        posture = "They feel safe speaking freely"
    elif comfort + trust >= 10:
        posture = "They are beginning to open up"
    style = "letting the conversation unfold"
    if playful >= 15:
        style = "trading playful asides"
    elif dynamics["assertiveness"] >= 15:
        style = "taking the lead"
    elif dynamics["tempo"] >= 10:
        style = "picking up the pace"
    feeling = "at their own pace"
    if irritation >= 5:
        feeling = "despite a prickly edge"
    elif resentment >= 8:
        feeling = "despite lingering hurt"
    elif mood["amusement"] >= 8:
        feeling = "with a barely hidden smile"
    elif mood["engagement"] >= 10:
        feeling = "with keen interest"
    narrative = f"{posture}, {style} {feeling}."
    recall = memories(campaign)
    if recall:
        narrative += " What stays with them — " + recall[0].rstrip(".!?") + "."
    chips = [
        p["label"] + " ✓"
        if not p.get("hidden") or p["id"] in campaign["discovered_preferences"]
        else "???"
        for p in profile.get("preferences", [])
    ]
    need = (
        next(
            (
                n["label"]
                for n in profile.get("need_pool", [])
                if n["id"] == scene["tonights_need"]
            ),
            None,
        )
        if scene["need_hits"] >= 2
        else None
    )
    return dict(
        archetype=archetype,
        narrative=narrative,
        mood_badges=badges,
        preference_chips=chips,
        need=need,
        action_chips=[a["label"] for a in available(state, profile)],
    )


def compile_behavior_prompt(state, profile):
    narrative = derive_relationship_summary(state, profile)["narrative"]
    parts = ["Stay in character.", narrative.split(" What stays with them")[0]]
    for memory in memories(state["campaign"])[:3]:
        parts.append("Recall: " + memory)
    for action in available(state, profile):
        if beat := safe_text(action["prompt_beat"]):
            parts.append("Story beat: " + beat)
    return "\n".join(parts)
