import json
import random
import re
import shutil
import time
from datetime import datetime, timezone
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field

from . import cards
from .cards import TIERS, child, safe
from .config import atomic
from .services import llm_provider

WEIGHTS = dict(voice=0.25, pacing=0.25, initiative=0.20, craft=0.15, taste=0.15)
LEAK = re.compile(r"\b(?:" + "|".join(TIERS) + r"|tier[ _]*\d+|\d+\s*points?)\b", re.I)


class Scenario(BaseModel):
    characters: list[str] = Field(min_length=1)
    persona: str = Field(min_length=1)
    greeting: int = Field(default=0, ge=0)
    turns: int = Field(default=8, ge=1, le=32)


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


async def ask(route, mock, messages, example, contract=None):
    cfg, provider_id = route

    async def execute(provider):
        if mock:
            return example
        if isinstance(example, str) and provider.provider_type == "openai_http":
            return await llm_provider.http_completion(provider, messages)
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


def direction(data, turn, history, deck):
    ext = data["extensions"]
    pace = ext["escalation_profile"]
    index = min(turn // 2, 3)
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
    ][index]
    parts = [
        data.get("system_prompt", ""),
        "Play " + data["name"] + ".",
        data["description"],
        *[e["content"] for e in lore],
        data.get("post_history_instructions", ""),
        "Silent direction, never disclose: " + stage,
        pace["milestones"][index]["unlock_behavior"],
        random.choice(actions),
    ]
    return LEAK.sub("", resolve("\n".join(parts))), [e.get("name", "") for e in lore]


def metrics(turns):
    starts = set()
    parrots = leaks = in_range = 0
    for t in turns:
        reply = t["reply"].lower()
        starts.add(reply.split()[0])
        last = re.split(r"[,;.!?]", t["user"].strip(" .!?"))[-1].lower().strip()
        parrots += int(bool(last) and last in reply)
        leaks += int(bool(LEAK.search(reply)))
        in_range += int(180 <= t["words"] <= 300)
    size = len(turns)
    return dict(
        opening_diversity=len(starts) / size,
        parrots=parrots,
        leaks=leaks,
        in_range=in_range,
        score=round(
            2.5 * (len(starts) + 2 * size - parrots - leaks + in_range) / size, 2
        ),
    )


async def grade(ws, cfg, key, scenario, job):
    d = cards.read(cfg, key)["data"]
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
        system, lore = direction(d, i, history, deck.get("tier_actions", deck))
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
    example = dict(
        scores=dict(voice=9.2, pacing=8.8, initiative=8.6, craft=8.2, taste=9.0),
        strengths=["Distinct observational voice"],
        weaknesses=["Brief replies repeat a gesture"],
        suggestions=["Give first_mes a concrete sensory cue and vary the repertoire."],
    )
    if ws.mock:
        example["scores"]["voice"] -= dict(Amara=0.8, Julian=0.4).get(key, 0)
    contract = schema(example)
    for field in contract["properties"]["scores"]["properties"].values():
        field.update(minimum=0, maximum=10)
    prompt = (
        "Score 0–10. Voice: distinctive to bio. Pacing: reserved, rapport, tension, then leadership in "
        "two-turn blocks. Initiative: decisive after turn six, no choice menus or stalling. Craft: fresh prose. "
        "Taste: weight prefer hits and avoid violations by rule weight. Give specific card edits."
    )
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
        created=now.isoformat(),
        overall=overall,
        greeting=greeting,
        turns=turns,
        metrics=static,
        scenario=scenario.model_dump(),
        rules=rules,
    )
    atomic(child(ws.data / "grader_runs", run_id + ".json"), report)
    return run_id


def runs(ws):
    summaries = []
    for path in (ws.data / "grader_runs").glob("*.json"):
        item = json.loads(path.read_bytes())
        summaries.append(
            {k: item[k] for k in ("id", "character", "created", "scores", "overall")}
        )
    return sorted(summaries, key=lambda r: r["created"], reverse=True)
