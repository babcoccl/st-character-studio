import json
import time
from collections import Counter

import pytest
from fastapi.testclient import TestClient

from app import draft, llm
from app.config import Workspace
from app.main import create_app
from app.services import llm_provider


def wait_job(client, job_id):
    for _ in range(100):
        res = client.get("/api/jobs/" + job_id).json()
        if res["status"] in ("completed", "failed"):
            return res
        time.sleep(0.05)
    raise AssertionError("Batch job did not finish in time")


def test_batch_directive_modes():
    all_ids = [p["id"] for p in draft.PASS_4_PRESETS]
    note_all, labels_all = draft.choose_batch_directives(
        all_ids, "all", "Extra rule", 0, all_ids[1:]
    )
    assert len(labels_all) == 5
    assert "Extra rule" in note_all

    flavor = all_ids[1:4]
    n0, l0 = draft.choose_batch_directives(all_ids, "base_plus_random", "", 0, flavor)
    n1, l1 = draft.choose_batch_directives(all_ids, "base_plus_random", "", 1, flavor)
    assert l0[0] == draft.PASS_4_PRESETS[0]["label"] and len(l0) == 2
    assert l1[0] == draft.PASS_4_PRESETS[0]["label"] and len(l1) == 2
    assert l0[1] != l1[1]
    assert n0 != n1


def test_batch_generate_and_delete(tmp_path):
    ws = Workspace(tmp_path, mock=True)
    with TestClient(create_app(ws)) as client:
        started = client.post(
            "/api/drafter/batch",
            json=dict(
                count=2,
                chip_mode="base_plus_random",
                run_portrait=True,
                run_grader=True,
                grader_turns=4,
            ),
        )
        assert started.is_success, started.text
        job = wait_job(client, started.json()["job_id"])
        assert job["status"] == "completed", job
        items = job["result"]["items"]
        assert len(items) == 2
        assert all(i["status"] == "completed" for i in items)
        assert all(isinstance(i["overall"], (int, float)) for i in items)
        names = [i["name"] for i in items]
        assert len(set(names)) == 2

        # Cards & PNGs committed and discoverable via roster + batch/latest
        roster_names = {p["name"] for p in client.get("/api/characters").json()}
        for name in names:
            assert name in roster_names
            assert (ws.cfg.cards_dir / f"{name}.json").is_file()
            assert (ws.cfg.st_chars_dir / f"{name}.png").is_file()

        latest = client.get("/api/drafter/batch/latest").json()
        assert latest["active_job"] is None
        assert len(latest["latest"]["items"]) == 2

        # Delete first generated character and verify cleanup
        victim = names[0]
        deleted = client.delete(f"/api/characters/{victim}")
        assert deleted.is_success
        assert not (ws.cfg.cards_dir / f"{victim}.json").exists()
        assert not (ws.cfg.st_chars_dir / f"{victim}.png").exists()

        latest_after = client.get("/api/drafter/batch/latest").json()["latest"]["items"]
        by_name = {i["name"]: i for i in latest_after}
        assert by_name[victim].get("deleted") is True
        assert not by_name[names[1]].get("deleted")


def test_validate_allows_pinned_hair_but_enforces_unique_names():
    shared_hair = dict(
        concepts=[
            dict(name="A", hair="silver", eyes="grey", archetype="Curator", pitch="P1"),
            dict(name="B", hair="silver", eyes="grey", archetype="Pilot", pitch="P2"),
            dict(name="C", hair="silver", eyes="grey", archetype="Chef", pitch="P3"),
        ]
    )
    # Without pinned visual_palette, shared hair is rejected
    with pytest.raises(llm_provider.ProviderError, match="hair"):
        draft.validate(1, shared_hair, [])
    # With pinned visual_palette, shared hair passes
    draft.validate(1, shared_hair, [], pinned_dimensions=["visual_palette"])
    # Duplicate names are STILL rejected even when visual_palette is pinned
    dup_name = dict(
        concepts=[
            dict(name="A", hair="silver", eyes="grey", archetype="Curator", pitch="P1"),
            dict(name="A", hair="silver", eyes="grey", archetype="Pilot", pitch="P2"),
            dict(name="C", hair="silver", eyes="grey", archetype="Chef", pitch="P3"),
        ]
    )
    with pytest.raises(llm_provider.ProviderError, match="name"):
        draft.validate(1, dup_name, [], pinned_dimensions=["visual_palette"])


def test_batch_multi_value_pins_cycle(tmp_path):
    ws = Workspace(tmp_path, mock=True)
    with TestClient(create_app(ws)) as client:
        started = client.post(
            "/api/drafter/batch",
            json=dict(
                count=3,
                pins=dict(
                    visual_palette=["auburn", "red", "blonde"],
                    age_bracket=["19-22"],
                ),
                run_portrait=False,
                run_grader=False,
            ),
        )
        assert started.is_success, started.text
        job = wait_job(client, started.json()["job_id"])
        assert job["status"] == "completed", job
        items = job["result"]["items"]
        assert len(items) == 3
        assert all(i["status"] == "completed" for i in items)
        assert all(i["seeds"]["age_bracket"] == "19-22" for i in items)
        assert {i["seeds"]["visual_palette"] for i in items} == {
            "auburn",
            "red",
            "blonde",
        }


def test_structured_batch_prompts_and_saved_cards(tmp_path, monkeypatch):
    ws = Workspace(tmp_path, mock=True)
    params = dict(
        count=4,
        run_portrait=False,
        run_grader=False,
        include=dict(
            hair_color=["Copper red", "Auburn"],
            body_type=["Fit dancer build"],
            age_bracket=["22–25", "26–32"],
        ),
        exclude=dict(genre_setting=["frontier"], distinguishing_features=["tattoos"]),
        global_exclude=["Glasses"],
    )
    prompts = []

    async def complete(provider, system, user, schema):
        context = json.loads(user)
        if "constraints" not in context:
            return draft.refinement_sample(draft.Draft(), context["previous"]["data"])
        assert "MUST AVOID" in system
        prompts.append(context["constraints"])
        seeds = context["seeds"]
        if not context["concept"]:
            result = draft.concepts(context["avoid"], seeds)
            for pitch in result["concepts"]:
                pitch["pitch"] += " " + seeds["visual_palette"]
            return result
        return draft.sample(3 if context["previous"] else 2, context["concept"], seeds)

    monkeypatch.setattr(llm_provider, "complete_json", complete)
    with TestClient(create_app(ws)) as client:
        ws.mock = False
        started = client.post("/api/drafter/batch", json=params)
        job = wait_job(client, started.json()["job_id"])
        items = job["result"]["items"]
        assert len(items) == 4 and all(i["status"] == "completed" for i in items), items
        for key in ("hair_color", "age_bracket"):
            counts = Counter(i["seeds"][key] for i in items)
            assert counts == {v: 2 for v in params["include"][key]}
        assert len(prompts) == 12
        for index, item in enumerate(items):
            seeds = item["seeds"]
            for block in prompts[index * 3 : index * 3 + 3]:
                assert (
                    block["appearance_requirements"]["hair_color"]
                    == seeds["hair_color"]
                )
                assert (
                    block["identity_requirements"]["age_bracket"]
                    == seeds["age_bracket"]
                )
                assert block["do_not_include"] == dict(
                    exclude=params["exclude"], global_exclude=["Glasses"]
                )
            card = client.get("/api/characters/" + item["name"]).json()["data"]
            ext = card["extensions"]
            assert ext["concept_seeds"] == seeds
            assert ext["constraints_summary"]["global_exclude"] == ["Glasses"]
            assert seeds["hair_color"] in ext["visual_profile"]["hair"]
            assert "Fit dancer build" in ext["visual_profile"]["body_signature"]
            assert seeds["visual_palette"] in card["description"]


def test_batch_skips_only_refinement_changes_with_excluded_terms(tmp_path, monkeypatch):
    ws = Workspace(tmp_path, mock=True)
    original = draft.refinement_sample

    def refinement(request, data):
        patch = original(request, data)
        patch["description"] += " Wearing glasses."
        patch["alternate_greetings"][1] = "The sci-fi frontier beckons."
        patch["deep_lore"]["keys"].append("GLASSES")
        patch["first_mes"] = "The harbor is quiet."
        return patch

    monkeypatch.setattr(draft, "refinement_sample", refinement)
    with TestClient(create_app(ws)) as client:
        response = client.post(
            "/api/drafter/batch",
            json=dict(
                count=1,
                run_portrait=False,
                run_grader=False,
                global_exclude=["Glasses"],
                exclude={"genre_setting": ["Sci-fi frontier"]},
            ),
        )
        job = wait_job(client, response.json()["job_id"])
        item = job["result"]["items"][0]
        assert item["status"] == "completed"
        card = client.get("/api/characters/" + item["name"]).json()["data"]
        assert card["first_mes"] == "The harbor is quiet."
        assert "APPEARANCE" in card["description"]
        assert "glasses" not in card["description"].casefold()
        assert "glasses" not in json.dumps(card["character_book"]).casefold()
        assert "frontier" not in str(card["alternate_greetings"]).casefold()


def test_mock_exclusions_across_pitches_and_saved_batch_card(tmp_path):
    ws = Workspace(tmp_path, mock=True)
    rules = dict(global_exclude=["MaP", "unsigned letter"])
    with TestClient(create_app(ws)) as client:
        response = client.post("/api/drafter/step/1", json=rules)
        assert response.is_success, response.text
        pitches = response.json()["concepts"]
        assert len(pitches) == 3
        assert "map" not in str(pitches).casefold()
        assert "unsigned letter" not in str(pitches).casefold()
        response = client.post(
            "/api/drafter/batch",
            json=dict(count=1, run_portrait=False, run_grader=False, **rules),
        )
        job = wait_job(client, response.json()["job_id"])
        item = job["result"]["items"][0]
        assert item["status"] == "completed", job
        data = client.get("/api/characters/" + item["name"]).json()["data"]
        data["extensions"].pop("constraints_summary")
        assert "map" not in json.dumps(data).casefold()
        assert "scroll" in data["first_mes"]


def test_reject_missing_traits_and_excluded_openings():
    constraints = dict(
        appearance_requirements={"hair_color": "Auburn"},
        do_not_include=dict(exclude={}, global_exclude=["glasses"]),
    )
    with pytest.raises(llm_provider.ProviderError, match="hair_color"):
        draft.validate_constraints(1, draft.concepts([]), constraints)
    with pytest.raises(llm_provider.ProviderError, match="glasses"):
        draft.validate_constraints(
            3, {"alternate_greetings": ["Glasses on the table."]}, constraints
        )


def test_craft_metrics_no_false_positives():
    good_turns = [
        dict(
            user="Yes, please.",
            reply="*She laughs softly in the warm glow of the lamp, tracing the rim of her glass.* "
            + "word " * 240,
            words=255,
        ),
        dict(
            user="Right here.",
            reply="*She steps closer into the cool night air, smiling right as the music fades.* "
            + "word " * 310,
            words=325,
        ),
    ]
    m = llm.metrics(good_turns)
    assert m["leaks"] == 0
    assert m["parrots"] == 0
    assert m["opening_diversity"] == 1.0
    assert m["in_range"] == 2
    assert m["score"] == 10.0

    bad_turns = [
        dict(
            user="Let's head upstairs to your loft.",
            reply="Head upstairs to your loft, huh? We just entered the 'Ignite' phase at 85 points.",
            words=16,
        ),
    ]
    b = llm.metrics(bad_turns)
    assert b["leaks"] == 1
    assert b["parrots"] == 1
    assert b["in_range"] == 0

    cliche_turns = [
        dict(
            user="Keep talking.",
            reply="*Her voice drops an octave in a melodic rasp, eyes dark with intoxicating hunger.* "
            + " ".join(f"w{i}" for i in range(190))
            + " Are you sure?",
            words=205,
        ),
        dict(
            user="Sure.",
            reply="*Another breathless shiver runs electric as her voice drops an octave.* "
            + " ".join(f"x{i}" for i in range(190))
            + " Ready now?",
            words=205,
        ),
        dict(
            user="Yes.",
            reply="*Her voice drops an octave again with a primal rasp.* "
            + " ".join(f"y{i}" for i in range(190))
            + " Do you dare?",
            words=205,
        ),
    ]
    cm = llm.metrics(cliche_turns)
    assert cm["cliches"] >= 6
    assert cm["question_endings"] == 3
    assert cm["repeated_phrases"] >= 1
    assert cm["score"] < 7.0


def test_tweak_from_report_endpoint(tmp_path):
    ws = Workspace(tmp_path, mock=True)
    with TestClient(create_app(ws)) as client:
        job_res = client.post(
            "/api/grader/run",
            json=dict(characters=["Elena"], persona="Witty", turns=4, greeting=0),
        )
        assert job_res.is_success
        job = wait_job(client, job_res.json()["job_id"])
        run_id = job["result"][0]

        tweak = client.post(
            f"/api/grader/runs/{run_id}/tweak",
            json=dict(note="Vary repeated descriptors"),
        )
        assert tweak.is_success, tweak.text
        body = tweak.json()
        assert body["character"] == "Elena"
        assert 1 <= len(body["proposed_changes"]) <= 3
        first = body["proposed_changes"][0]
        assert first["path"] == "data.post_history_instructions"
        assert first["reason"]
        assert first["after"] != first["before"]


def test_direction_post_threshold_gating_and_rules():
    from app import cards

    d = cards.blank("Sample")["data"]
    rules = [dict(polarity="prefer", weight=9, directive="Use crisp sensory detail")]
    early, _ = llm.direction(
        d, 0, [], {}, rules=rules, post_threshold_note="POST_THRESHOLD_ONLY"
    )
    late, _ = llm.direction(
        d, 6, [], {}, rules=rules, post_threshold_note="POST_THRESHOLD_ONLY"
    )
    assert "POST_THRESHOLD_ONLY" not in early
    assert "POST_THRESHOLD_ONLY" in late
    assert "Use crisp sensory detail" in early
    assert "Use crisp sensory detail" in late
