import json
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app import concepts, draft, cards
from app.config import Workspace
from app.main import create_app
from app.services import llm_provider


@pytest.fixture
def studio(tmp_path):
    ws = Workspace(tmp_path, True)
    with TestClient(create_app(ws)) as client:
        yield ws, client


def test_pools_and_locked_rolls(studio):
    ws, client = studio
    url = "/api/drafter/concept-pools"
    deck = client.get(url).json()
    deck["core_motivation"] = ["Returning home"]
    assert client.put(url, json=deck).json() == deck
    assert json.loads((ws.data / "concept_pools.json").read_bytes()) == deck
    assert client.put(url, json={**deck, "age_bracket": []}).status_code == 422
    params = {
        "locked": {"personality_contrast": "Custom", "age_bracket": "34"},
        "genre_filter": "noir",
        "count": 50,
    }
    rolls = client.post("/api/drafter/roll-seeds", json=params).json()["rolls"]
    assert len(rolls) == 50
    for r in rolls:
        assert r["seeds"]["genre_setting"] == "Noir lounge"
        assert (
            r["seeds"]["age_bracket"] == "34"
            and r["seeds"]["personality_contrast"] == "Custom"
        )
        assert r["seeds"]["core_motivation"] == "Returning home"
        assert r["fresh"].keys() == r["seeds"].keys() == deck.keys()
        assert 0 <= r["novelty_score"] <= 100
    assert len({r["seeds"]["occupation_context"] for r in rolls}) > 1


def test_palette_weights(studio, monkeypatch):
    ws, client = studio
    deck = concepts.deck(ws)
    deck["hair_color"] = [
        cards.traits(cards.read(ws.cfg, "Elena"))["hair"],
        "Ocean blue",
    ]
    concepts.deck(ws, concepts.Pools(**deck))
    values = {}

    def choose(options, weights, k):
        values.update(zip(options, weights))
        return [options[0]]

    monkeypatch.setattr(concepts.random, "choices", choose)
    roll = client.post("/api/drafter/roll-seeds", json={}).json()["rolls"][0]
    assert not roll["fresh"]["visual_palette"]
    assert values[roll["seeds"]["hair_color"]] < values["Ocean blue"] == 1
    assert roll["seeds"]["hair_color"] in roll["seeds"]["visual_palette"]


def test_legacy_pool_migration_and_update(studio):
    ws, client = studio
    path = ws.data / "concept_pools.json"
    legacy = {k: [f"Custom {k}"] for k in (*concepts.IDENTITY, "visual_palette")}
    path.write_text(json.dumps(legacy), encoding="utf-8")
    url = "/api/drafter/concept-pools"
    pools = client.get(url).json()
    assert pools == json.loads(path.read_bytes()) == concepts.DEFAULTS | legacy
    pools["hair_color"] = ["Blue"]
    pools["distinguishing_features"] = []
    assert client.put(url, json=pools).is_success
    assert client.put(url, json=legacy).json() == pools
    result = client.post("/api/drafter/roll-seeds", json={}).json()
    assert result["rolls"][0]["seeds"]["distinguishing_features"] == ""


def test_structured_roll_and_exclusions(studio):
    _, client = studio
    params = dict(
        include={"hair_color": ["Auburn", "Ocean blue", "Silver blonde"]},
        exclude={"hair_color": ["SILVER"], "genre_setting": ["frontier", "fantasy"]},
        global_exclude=["glASSES", "tattoo"],
        count=60,
    )
    rolls = client.post("/api/drafter/roll-seeds", json=params).json()["rolls"]
    assert {r["seeds"]["hair_color"] for r in rolls} == {"Auburn", "Ocean blue"}
    for roll in rolls:
        seeds = roll["seeds"]
        assert seeds["visual_palette"] == concepts.palette(seeds)
        assert not concepts.banned(
            " ".join(seeds.values()), ["glasses", "tattoo", "frontier", "fantasy"]
        )


@pytest.mark.parametrize("endpoint", ["roll-seeds", "batch", "step/1"])
def test_constraints_rejected_before_generation(studio, endpoint):
    _, client = studio
    for params in [
        dict(
            include={"hair_color": ["Auburn", "Copper red"]},
            exclude={"hair_color": ["auburn"]},
        ),
        dict(exclude={"hair_color": concepts.DEFAULTS["hair_color"]}),
        dict(include={"hair_color": ["Copper red"]}, global_exclude=["COPPER"]),
        dict(locked={"hair_color": "Auburn"}, global_exclude=["Auburn"]),
    ]:
        res = client.post("/api/drafter/" + endpoint, json=params)
        assert res.status_code == 422 and "Hair color" in res.json()["detail"]


def test_scoped_eye_ban_allows_required_blue_hair(studio):
    _, client = studio
    rules = dict(
        include={"hair_color": ["Ocean blue"]}, exclude={"eye_color": ["blue"]}
    )
    seeds = client.post("/api/drafter/roll-seeds", json=rules).json()["rolls"][0][
        "seeds"
    ]
    body = dict(seeds=seeds, **rules)
    for index in range(1, 4):
        response = client.post(f"/api/drafter/step/{index}", json=body)
        assert response.is_success, response.text
        if index == 1:
            body["concept"] = response.json()["concepts"][0]
        else:
            body["card"] = response.json()["card"]
    assert "Ocean blue hair" in body["card"]["data"]["description"]
    _, constraints = draft.constraint_context(studio[0], draft.Draft(**body))
    assert draft.excluded_term({"eyes": "Ocean blue"}, constraints) == "blue"
    assert draft.excluded_term("Ocean blue hair and blue eyes", constraints) == "blue"
    assert draft.excluded_term("Her hair is Ocean blue.", constraints) is None
    data = body["card"]["data"]
    for phrase in ("Ocean blue hair and Ocean blue eyes", "Her eyes are OCEAN BLUE."):
        with pytest.raises(llm_provider.ProviderError, match="excluded trait: blue"):
            draft.validate_constraints(
                3, {"description": data["description"] + " " + phrase}, constraints
            )

    reverse = dict(
        appearance_requirements={"eye_color": "Deep brown"},
        do_not_include=dict(exclude={"hair_color": ["brown"]}, global_exclude=[]),
    )
    assert draft.excluded_term("Deep brown eyes, auburn hair", reverse) is None
    assert draft.excluded_term("Deep brown eyes, deep brown hair", reverse) == "brown"
    assert (
        draft.excluded_term("Her eyes follow a strand of brown curly hair", reverse)
        == "brown"
    )
    assert (
        draft.excluded_term("Her eyes are deep brown beneath auburn hair", reverse)
        is None
    )


def test_eye_ban_with_hair_dye_twist(studio):
    _, client = studio
    twist = "She dyes her hair Chestnut brown"
    rules = dict(
        include={"hair_color": ["Chestnut brown"], "eye_color": ["Emerald green"]},
        exclude={"eye_color": ["brown"]},
        custom_twist=twist,
    )
    url = "/api/drafter/step/1"
    response = client.post(url, json=rules)
    assert response.is_success, response.text
    assert all(twist in pitch["pitch"] for pitch in response.json()["concepts"])

    rules["custom_twist"] = "Chestnut brown hair frames her emerald green eyes."
    assert client.post(url, json=rules).is_success
    rules["custom_twist"] = "Chestnut brown hair frames her chestnut brown eyes."
    assert client.post(url, json=rules).status_code == 422
    for twist in (
        "She brushes hair off brown-green eyes.",
        "Her hair frames brown almond-shaped eyes.",
    ):
        response = client.post(url, json={**rules, "custom_twist": twist})
        assert response.status_code == 422
        assert "excluded trait: brown" in response.json()["detail"]

    rules["custom_twist"] = twist + " and her eyes are Chestnut brown."
    response = client.post(url, json=rules)
    assert response.status_code == 422
    assert "excluded trait: brown" in response.json()["detail"]

    rules["custom_twist"] = "She wears a brown coat."
    assert client.post(url, json=rules).is_success
    rules["global_exclude"] = ["coat"]
    assert client.post(url, json=rules).status_code == 422


def test_color_predicates_after_prepositions(studio):
    _, client = studio
    rules = dict(
        include={"hair_color": ["Honey blonde"], "eye_color": ["Deep brown"]},
        exclude={"hair_color": ["brown"], "eye_color": ["blue"]},
    )
    url = "/api/drafter/step/1"
    for twist, color in (
        ("Her hair beneath her hat is brown.", "brown"),
        ("Her eyes behind her glasses are blue.", "blue"),
        ("Blonde hair with eyes that are blue.", "blue"),
    ):
        response = client.post(url, json={**rules, "custom_twist": twist})
        assert response.status_code == 422
        assert f"excluded trait: {color}" in response.json()["detail"]

    rules["custom_twist"] = (
        "Her hair beneath a brown hat is blonde. Her eyes behind blue frames are brown."
    )
    response = client.post(url, json=rules)
    assert response.is_success, response.text


def test_constraint_presets(studio):
    ws, client = studio
    url = "/api/drafter/constraint-presets"
    assert client.get(url).json() == []
    preset = dict(
        name="Coastal",
        include={"hair_color": ["Auburn"]},
        exclude={},
        global_exclude=["Glasses"],
        custom_twist="A storm",
    )
    assert client.post(url, json=preset).json() == [preset]
    preset["custom_twist"] = "A regatta"
    assert client.post(url, json=preset).json() == [preset]
    assert (ws.data / "drafter_presets.json").exists()
    assert client.get(url).json() == [preset]
    assert client.delete(url, params={"name": "Coastal"}).json() == []
    assert client.get(url).json() == []


def test_lint_recognizes_rolled_heritage_only_when_present():
    card = cards.blank("Robin")
    ext = card["data"]["extensions"]
    ext["concept_seeds"] = {"ethnicity_heritage": "Black / Afro-Caribbean"}
    ext["visual_profile"]["core_visual"] = "Black / Afro-Caribbean, warm gray eyes"
    warning = "Check ethnicity or visual anchor in core visual"
    assert warning not in cards.lint(None, card, known={})
    ext["visual_profile"]["core_visual"] = "Warm gray eyes"
    assert warning in cards.lint(None, card, known={})


def test_route_overrides_and_diff(studio):
    ws, client = studio
    body = {
        "seeds": {"genre_setting": "Noir lounge"},
        "custom_twist": "A surprise inheritance",
    }
    for i in range(1, 5):
        url = f"/api/drafter/step/{i}"
        response = client.post(url, json=body).json()
        assert response["provider_used"] == (
            "devin_cli_astra" if i < 4 else "local_gemma4"
        )
        override = "local_gemma4" if i < 4 else "devin_cli_astra"
        assert (
            client.post(url, json={**body, "provider_id": override}).json()[
                "provider_used"
            ]
            == override
        )
        assert response["latency_ms"] >= 0 and response["fallback_from"] is None
        if i == 1:
            body["concept"] = response["concepts"][0]
            assert "inheritance" in body["concept"]["pitch"]
        elif i < 4:
            body["card"] = response["card"]
        else:
            assert response["proposed_changes"]
            assert len(body["card"]["data"]["character_book"]["entries"]) == 5
    assert (
        client.post("/api/drafter/step/1", json={"provider_id": "missing"}).status_code
        == 422
    )
    path = "/api/characters/Elena"
    original = client.get(path).json()
    pending = deepcopy(original)
    pending["data"]["first_mes"] = "Unsaved opening"
    flags = dict(
        card=pending,
        generate_tier_actions=False,
        generate_wardrobe_and_arc=False,
        sharpen_takeover_and_pacing=False,
        add_deep_flavor_lorebook=False,
    )
    reply = client.post(path + "/local-refine", json=flags).json()
    assert reply["provider_used"] == "local_gemma4"
    changes = {item["path"]: item for item in reply["proposed_changes"]}
    assert set(changes) == {
        "data.description",
        "data.first_mes",
        "data.alternate_greetings",
    }
    assert changes["data.first_mes"]["before"] == "Unsaved opening"
    assert client.get(path).json() == original


@pytest.mark.parametrize("filename", ["wrong.jpg", "../wrong.png"])
def test_invalid_generated_avatar_retries_profiles(studio, monkeypatch, filename):
    ws, client = studio
    ws.mock = False
    concept = draft.concepts([])["concepts"][0]

    async def profiles(provider, system, user, schema):
        result = draft.sample(2, concept)
        if provider.provider_type == "cli_command":
            result["visual_profile"]["avatar_file"] = filename
        return result

    monkeypatch.setattr(llm_provider, "complete_json", profiles)
    result = client.post("/api/drafter/step/2", json={"concept": concept}).json()
    assert result["fallback_from"] == "devin_cli_astra"
    assert result["provider_used"] == "local_gemma4"
    assert cards.visual(result["card"])["avatar_file"] == concept["name"] + ".png"


def test_real_routing_with_stubbed_http(studio, monkeypatch):
    ws, client = studio
    ws.mock = False
    captured = []

    async def request(provider, system, user, schema):
        captured.append((provider.id, json.loads(user)))
        if provider.provider_type == "cli_command":
            raise llm_provider.ProviderError("CLI timed out")
        return draft.refinement_sample(
            draft.Draft(), cards.read(ws.cfg, "Elena")["data"]
        )

    monkeypatch.setattr(llm_provider, "complete_json", request)
    url = "/api/characters/Elena/local-refine"
    body = dict(local_direction_note="Keep the hook", provider_id="devin_cli_astra")
    result = client.post(url, json=body).json()
    assert (
        result["fallback_from"] == "devin_cli_astra"
        and result["provider_used"] == "local_gemma4"
    )
    assert captured[0][1] == captured[1][1]
    context = captured[0][1]
    assert context["previous"] == cards.read(ws.cfg, "Elena")
    assert context["local_direction_note"] == "Keep the hook"
    assert len(context["taste_rules"]) == 3
    client.post(url, json={"use_taste_rules": False})
    assert captured[-1][1]["taste_rules"] == []


def test_legacy_authenticated_url_round_trips_privately(tmp_path):
    url = "https://example:placeholder@localhost:8000/v1"
    legacy = {"profiles": [{"name": "legacy", "url": url, "model": "test"}]}
    (tmp_path / "studio.config.json").write_text(json.dumps(legacy))
    ws = Workspace(tmp_path, False)
    public = ws.public()
    assert public["llm_providers"][0]["base_url"] == "https://localhost:8000/v1"
    assert "placeholder" not in json.dumps(public)
    ws.update(type(ws.cfg).model_validate(public))
    assert Workspace(tmp_path, False).cfg.provider("profile_0").base_url == url
    public["llm_providers"][0]["base_url"] = "https://other.local/v1"
    ws.update(type(ws.cfg).model_validate(public))
    assert ws.cfg.provider("profile_0").base_url == "https://other.local/v1"


def test_provider_smoke_and_secrets(studio):
    ws, client = studio
    cfg = client.get("/api/system/config").json()
    cli = cfg["llm_providers"][1]
    cli["env_overrides"] = {"TEST": "sample-value"}
    reply = client.put("/api/system/config", json=cfg)
    assert reply.is_success and "sample-value" not in reply.text
    assert client.put("/api/system/config", json=reply.json()).is_success
    assert ws.cfg.provider(cli["id"]).env_overrides["TEST"] == "sample-value"
    assert client.post("/api/system/providers/devin_cli_astra/test").json()["ok"]
    cfg["llm_providers"].pop()
    assert client.put("/api/system/config", json=cfg).status_code == 422
