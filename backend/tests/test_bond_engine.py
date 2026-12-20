import asyncio
import json
import re
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import bond_engine as engine, cards, draft, llm
from app.config import Workspace
from app.main import create_app

PACKAGE = Path(__file__).resolve().parents[2] / "packages/bond-engine"
FIXTURE = json.loads((PACKAGE / "fixtures.json").read_bytes())


def replay():
    profile = FIXTURE["profile"]
    campaign = engine.create_initial_campaign_state(profile)
    scene = engine.create_initial_scene_state(profile, campaign, lambda: 0)
    scene["public"] = True
    state = dict(campaign=campaign, scene=scene)
    for turn in FIXTURE["turns"]:
        state = engine.step_turn(state, profile, FIXTURE["base"] | turn)
        yield dict(
            state=state,
            summary=engine.derive_relationship_summary(state, profile),
            prompt=engine.compile_behavior_prompt(state, profile),
        )


@pytest.mark.skipif(
    not shutil.which("node"), reason="Cross-runtime comparison requires Node"
)
def test_exact_parity_every_turn():
    script = """
        import {readFileSync} from 'node:fs';
        import {replay} from './replay.mjs';
        console.log(JSON.stringify(replay(JSON.parse(readFileSync('fixtures.json','utf8')))));
    """
    js = subprocess.check_output(
        ["node", "--input-type=module", "-e", script], cwd=PACKAGE
    )
    assert list(replay()) == json.loads(js)


def test_replay_and_prompt_safety():
    run = list(replay())
    assert run[0]["state"]["newly_discovered"] == ["wit"]
    assert run[1]["state"]["satiated_tags"] == ["witty_banter"]
    assert run[4]["state"]["scene"]["mood"]["resentment"] == 100
    assert run[5]["state"]["campaign"]["bond"]["trust"] == -25.446
    assert run[6]["state"]["scene"]["mood"]["irritation"] == 0
    assert run[10]["state"]["satiated_tags"] == []
    assert run[-1]["state"]["scene"]["heat"] == 143.941
    assert run[-1]["summary"]["archetype"] == "Love-Hate Tension"
    assert "lighthouse" in run[0]["prompt"]
    assert "Share the map" in run[1]["prompt"]
    profile = deepcopy(FIXTURE["profile"])
    for word in [
        *cards.TIERS,
        "Affection",
        "Trust",
        "Irritation",
        "Familiarity",
        "points",
        "０",
    ]:
        profile["special_actions"][0]["prompt_beat"] = f"Reveal {word} now"
        assert "Reveal" not in engine.compile_behavior_prompt(run[1]["state"], profile)
    for item in run:
        assert not re.search(r"\b(she|her)\b", item["summary"]["narrative"], re.I)
        assert not re.search(r"\d|points|trust|inferno", item["prompt"], re.I)


@pytest.mark.parametrize(
    "key,field,value",
    [
        ("preferences", "score", -101),
        ("preferences", "importance", 101),
        ("preferences", "min_tier", 0),
        ("preferences", "hidden", "false"),
        ("limits", "severity", "hard"),
        ("limits", "condition", "never"),
        ("special_actions", "requires", {"min_tier": 8}),
        ("need_pool", "boost_tags", ["invalid"]),
    ],
)
def test_profile_validation(key, field, value):
    profile = deepcopy(FIXTURE["profile"])
    profile[key][0][field] = value
    with pytest.raises(ValidationError):
        cards.RelationshipProfile.model_validate(profile)


def test_legacy_profile_and_pass_two(tmp_path):
    ws = Workspace(tmp_path, True)
    card = cards.blank("Ada")
    ext = card["data"]["extensions"]
    del ext["relationship_profile"]
    ext["escalation_profile"].update(
        likes_triggers=["Reading"], dislikes_triggers=["Interruptions"]
    )
    cards.Card.model_validate(card)
    cards.save(ws.cfg, "Ada", card, True)
    ext = cards.read(ws.cfg, "Ada")["data"]["extensions"]
    assert list(ext)[: len(cards.EXT)] == cards.EXT
    assert [p["score"] for p in ext["relationship_profile"]["preferences"]] == [60, -60]
    result = draft.sample(2, draft.concepts([])["concepts"][0])
    draft.validate(2, result, [])
    rel = result["relationship_profile"]
    assert (
        len(rel["need_pool"]) == 3
        and len(rel["limits"]) == len(rel["special_actions"]) == 2
    )
    for p in rel["preferences"]:
        p["hidden"] = False
    with pytest.raises(ValueError):
        draft.validate(2, result, [])


def test_campaign_survives_restart_and_resets_for_replacement(tmp_path):
    ws = Workspace(tmp_path, True)
    app = create_app(ws)
    card = cards.read(ws.cfg, "Elena")
    card["data"]["extensions"]["relationship_profile"] = draft.starter_relationship()
    cards.save(ws.cfg, "Elena", card)

    def grade(mode, turns):
        scenario = llm.Scenario(
            characters=["Elena"], persona="Curious", relationship=mode, turns=turns
        )
        uid = asyncio.run(
            llm.grade(ws, ws.cfg, "Elena", scenario, dict(logs=[], current=0))
        )
        return json.loads((ws.data / "grader_runs" / (uid + ".json")).read_bytes())[
            "relationship"
        ]

    first = grade("fresh", 8)
    assert first["discovered_count"] == 2 and first["hidden_total"] == 3
    assert first["unlocked"] and first["memories"]
    ws = Workspace(tmp_path, True)
    second = grade("continue", 1)
    assert second["scene"]["turn"] == 1
    assert second["campaign"]["memories"] == first["memories"]
    assert second["discovered_count"] == 0
    fresh = grade("fresh", 1)
    assert not fresh["campaign"]["memories"]
    assert fresh["campaign"]["bond"]["trust"] == 0
    grade("continue", 8)
    with TestClient(app) as client:
        assert client.delete("/api/characters/Elena").is_success
    cards.save(ws.cfg, "Elena", card, True)
    assert grade("continue", 1)["campaign"] == fresh["campaign"]


def test_comparison_replays_original_campaign_without_advancing_it(tmp_path):
    ws = Workspace(tmp_path, True)
    create_app(ws)

    def run(mode, turns, replay_of=None):
        scenario = llm.Scenario(
            characters=["Elena"],
            persona="Curious",
            relationship=mode,
            turns=turns,
            replay_of=replay_of,
        )
        uid = asyncio.run(
            llm.grade(ws, ws.cfg, "Elena", scenario, dict(logs=[], current=0))
        )
        return json.loads((ws.data / "grader_runs" / (uid + ".json")).read_bytes())

    card = cards.read(ws.cfg, "Elena")
    profile = card["data"]["extensions"]["relationship_profile"]
    profile["need_pool"] = [
        dict(id="original", label="A laugh", boost_tags=["shared_humor"])
    ]
    cards.save(ws.cfg, "Elena", card)
    run("fresh", 8)
    original = run("continue", 1)
    run("fresh", 1)
    comparison = run("continue", 1, original["id"])
    assert comparison["relationship"] == original["relationship"]
    profile["need_pool"] = [
        dict(id="new", label="Curiosity", boost_tags=["thoughtful_question"])
    ]
    cards.save(ws.cfg, "Elena", card)
    updated = run("continue", 1, original["id"])["relationship"]["scene"]
    assert updated["tonights_need"] == "new" and updated["need_hits"] == 1
    profile["need_pool"].append(
        dict(id="another", label="Support", boost_tags=["offers_support"])
    )
    cards.save(ws.cfg, "Elena", card)
    first = run("continue", 1, original["id"])["relationship"]
    assert first["scene"]["tonights_need"] in {"new", "another"}
    assert run("continue", 1, original["id"])["relationship"] == first
    profile["need_pool"] = []
    cards.save(ws.cfg, "Elena", card)
    removed = run("continue", 1, original["id"])["relationship"]["scene"]
    assert removed["tonights_need"] is None
    assert not run("continue", 1)["relationship"]["campaign"]["memories"]


def test_direction_uses_simulated_milestones():
    data = cards.blank("Ada")["data"]
    milestones = data["extensions"]["escalation_profile"]["milestones"]
    milestones[5]["unlock_behavior"] = "Reveal the route."
    late, _ = llm.direction(
        data, 7, [], {}, scene={"tier": 2, "heat": 40}, post_threshold_note="Lead now"
    )
    assert "Lead now" not in late and "Build rapport" in late
    early, _ = llm.direction(
        data, 1, [], {}, scene={"tier": 6, "heat": 160}, post_threshold_note="Lead now"
    )
    assert "Reveal the route" in early and "Lead now" in early


def test_judge_and_direction_wait_for_takeover_threshold(tmp_path, monkeypatch):
    ws = Workspace(tmp_path, True)
    create_app(ws)
    card = cards.read(ws.cfg, "Elena")
    ext = card["data"]["extensions"]
    pace = ext["escalation_profile"]
    for milestone, at in zip(pace["milestones"], [0, 1, 2, 3]):
        milestone["at"] = at
    pace["milestones"][3]["unlock_behavior"] = "Lead the expedition."
    ext["tier_actions"]["tier_4"] = ["Take charge."]
    cards.save(ws.cfg, "Elena", card)
    prompts = []

    async def capture(route, mock, messages, example, contract=None):
        prompts.append(messages[0]["content"])
        return example

    monkeypatch.setattr(llm, "ask", capture)
    scenario = llm.Scenario(
        characters=["Elena"], persona="Curious", relationship="fresh", turns=1
    )
    uid = asyncio.run(
        llm.grade(ws, ws.cfg, "Elena", scenario, dict(logs=[], current=0))
    )
    scene = json.loads((ws.data / "grader_runs" / (uid + ".json")).read_bytes())[
        "relationship"
    ]["scene"]
    assert scene["tier"] == 4 and scene["heat"] < pace["threshold_points"]
    assert "Lead the expedition" not in prompts[1] and "Take charge" not in prompts[1]
    assert "Stages by turn: [3]" in prompts[2] and "turn six" not in prompts[2]
    assert "no choice menus or stalling" in prompts[2]
    assert "after turn six, no choice menus or stalling" in llm.grader_judge_prompt(True)
    scene["heat"] = pace["threshold_points"]
    assert llm.pacing_stage(scene, pace) == 4
    assert (
        "Lead the expedition" in llm.direction(card["data"], 0, [], {}, scene=scene)[0]
    )


def test_live_classifier_routes_only_the_classification_contract(tmp_path, monkeypatch):
    ws = Workspace(tmp_path, False)
    ws.cfg.routing.grader_provider_id = "devin_cli_astra"
    providers = []
    profile = draft.starter_relationship()
    move = FIXTURE["base"] | {"tags": ["active_listening"]}

    async def complete(provider, system, user, contract):
        providers.append(provider.id)
        assert contract["additionalProperties"] is False
        assert set(contract["required"]) == set(move)
        assert (
            contract["properties"]["tags"]["items"]["enum"] == engine.INTERACTION_TAGS
        )
        payload = json.loads(user)
        assert payload["preferences"][0] == ["pref_curiosity", "Curiosity"]
        assert payload["conversation"][-1]["content"] == "I'm listening."
        if provider.provider_type == "cli_command":
            return move | {"tags": ["active_listening", "active_listening"]}
        return move

    monkeypatch.setattr(llm.llm_provider, "complete_json", complete)
    history = [dict(role="user", content="I'm listening.")]
    assert asyncio.run(llm.classify(ws, ws.cfg, profile, history, 0)) == move
    assert providers == ["devin_cli_astra", ws.cfg.routing.fallback_provider_id]
