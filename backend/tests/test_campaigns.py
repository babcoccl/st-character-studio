import base64
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import campaigns, cards, config, wardrobe
from app.main import create_app

ROOT = "/api/campaigns"
BRIEF = dict(
    concept_brief="A lost journal", genre="Mystery", chapter_count=3, role_count=3
)
NAMES = ["Elena", "Julian", "Amara"]


@pytest.fixture
def studio(tmp_path):
    ws = config.Workspace(tmp_path, True)
    with TestClient(create_app(ws)) as client:
        yield ws, client


def ok(response):
    assert response.is_success, response.text
    return response.json()


def draft(client):
    return ok(client.post(ROOT + "/draft/outline", json=BRIEF))


def cast_story(client):
    story = draft(client)
    for role, name in zip(story["roles"], NAMES, strict=True):
        role["cast_character"] = name
    story["roles"][0]["wardrobe_collection_id"] = 1
    story["chapters"][0]["active_roles"].pop()
    story["roles"][2]["entry_chapter"] = 2
    story["world_lore"][0]["content"] += "\n@@activate"
    return ok(client.post(ROOT, json=story))


def test_story_first_crud(studio):
    ws, c = studio
    paths = ok(c.get("/api/system/health"))["paths"]
    assert "campaigns_dir" in paths and "st_worlds_dir" in paths
    assert (
        c.post(ROOT + "/draft/outline", json={**BRIEF, "chapter_count": 7}).status_code
        == 422
    )
    story = draft(c)
    assert not ok(c.get(ROOT))
    assert len(story["chapters"]) == len(story["roles"]) == 3
    assert all(not r["cast_character"] for r in story["roles"])
    saved = ok(c.post(ROOT, json=story))
    url = ROOT + "/" + saved["id"]
    assert (ws.data / "campaigns" / (saved["id"] + ".json")).is_file()
    assert ok(c.get(url)) == saved
    assert c.post(ROOT, json=story).status_code == 409
    assert c.post(url + "/compile").status_code == 422
    saved["tone"] = "Wry"
    assert ok(c.put(url, json=saved))["tone"] == "Wry"
    assert c.put(url, json=saved).status_code == 409
    assert ok(c.get(ROOT))[0]["cast_count"] == 0
    assert c.post(ROOT, json={"id": "../escaped"}).status_code == 400
    ok(c.delete(url))
    assert c.get(url).status_code == 404
    assert ok(c.post(ROOT))["chapters"] == []


def test_same_id_in_different_campaign_folders_has_independent_covers(studio):
    ws, c = studio
    original = ws.cfg.campaigns_dir
    story = cast_story(c)
    url = ROOT + "/" + story["id"]
    ok(c.post(url + "/cover"))
    cover = c.get(url + "/cover").content
    ws.cfg.campaigns_dir = ws.data / "other"
    assert cast_story(c)["id"] == story["id"]
    assert c.get(url + "/cover").status_code == 404
    ok(c.post(url + "/cover"))
    ok(c.delete(url))
    ws.cfg.campaigns_dir = original
    assert c.get(url + "/cover").content == cover


def test_cast_cover_refine_and_v2_compile(studio, monkeypatch):
    ws, c = studio
    roster = ok(c.get("/api/characters"))
    originals = {p: p.read_bytes() for p in ws.cfg.cards_dir.glob("*.json")}
    story = cast_story(c)
    slug = story["id"]
    url = ROOT + "/" + slug
    integrated = ok(c.post(url + "/cast/integrate"))
    assert all(r["cast_character"] in r["tie_in_hook"] for r in integrated["roles"])
    assert "Julian" in integrated["pair_dynamics"][0]["tension"]
    first = integrated["chapters"][0]["opening_scene"]
    assert "Elena" in first and "Julian" in first and "Amara" not in first
    diff = ok(c.post(url + "/refine"))
    assert diff["before"] == ok(c.get(url)) == integrated
    assert diff["after"]["chapters"][0]["beats"] != integrated["chapters"][0]["beats"]
    ok(c.put(url, json=diff["after"]))
    ok(c.post(url + "/cover"))
    cover = c.get(url + "/cover").content
    assert cover == (ws.data / "campaigns" / slug / "cover.png").read_bytes()
    monkeypatch.setattr(
        config, "local_prompts", lambda: {"campaign_director_rules": "Stay on deck."}
    )
    result = ok(c.post(url + "/compile"))
    assert result["cast_count"] == 3 and not result["warnings"]
    cardfile, png, worldfile = [
        Path(result[key])
        for key in ("card_json_path", "card_png_path", "world_json_path")
    ]
    assert cardfile == ws.cfg.campaigns_dir / (slug + "_Director.json")
    assert png == ws.cfg.st_chars_dir / (story["title"] + ".png")
    assert worldfile == ws.cfg.st_worlds_dir / (slug + "_World.json")
    entries = json.loads(worldfile.read_bytes())["entries"]
    assert (
        list(entries) == [str(i) for i in range(result["lore_entry_count"])]
        and len(entries) == 8
    )
    for key, item in entries.items():
        assert item["uid"] == int(key)
        assert set(item) == set(
            "uid key keysecondary comment content constant selective selectiveLogic order position disable depth sticky probability".split()
        )
        assert "@@" not in item["content"]
        assert item["constant"] == (item["comment"] == "Cast Dynamics")
    assert entries["1"]["key"][:2] == ["Elena", "Elena Moreau"]
    assert "Art conservator" in entries["1"]["content"]
    chunks = list(cards.chunks(png.read_bytes()))
    assert [d for k, d, _ in chunks if k == b"IDAT"] == [
        d for k, d, _ in cards.chunks(cover) if k == b"IDAT"
    ]
    (payload,) = [d for k, d, _ in chunks if k == b"tEXt"]
    assert payload.startswith(b"chara\0")
    card = json.loads(base64.b64decode(payload.split(b"\0")[1]))
    assert card == json.loads(cardfile.read_bytes())
    assert "@@" not in json.dumps(card)
    assert card["spec"] == "chara_card_v2" and card["spec_version"] == "2.0"
    data = card["data"]
    assert data["first_mes"] == diff["after"]["chapters"][0]["opening_scene"]
    assert data["post_history_instructions"] == "Stay on deck."
    assert data["extensions"]["world"] == worldfile.stem
    manifest = data["extensions"]["campaign_manifest"]
    assert "On stage: Elena, Julian." in data["description"]
    for chapter in manifest["chapters"]:
        assert chapter["objective"] in data["description"]
        assert chapter["exit_condition"] in data["description"]
        assert all(beat in data["description"] for beat in chapter["beats"])
    assert manifest["id"] == slug and len(manifest["roles"]) == 3
    role = manifest["roles"][0]
    assert (
        role["wardrobe_profile"]["outfits"]
        == wardrobe.get_collection(ws.cfg, 1)["outfits"]
    )
    assert role["character_name"] == "Elena" and role["slug"] == "elena"
    for field in ("relationship_profile", "visual_profile", "escalation_profile"):
        assert role[field] == cards.read(ws.cfg, "Elena")["data"]["extensions"][field]
    assert ok(c.get("/api/characters")) == roster
    assert all(p.read_bytes() == raw for p, raw in originals.items())
    assert ok(c.get(ROOT))[0]["compiled"]
    ok(c.post(url + "/compile"))
    ok(c.delete(url + "?remove_exports=true"))
    assert not any(path.exists() for path in [cardfile, png, worldfile])


def test_placeholder_and_collision_protection(studio):
    ws, c = studio
    story = cast_story(c)
    slug = story["id"]
    url = ROOT + "/" + slug
    avatar = ws.cfg.st_chars_dir / "Elena.png"
    original = avatar.read_bytes()
    ok(c.put(url, json={**story, "title": "Elena"}))
    assert c.post(url + "/compile").status_code == 409
    assert avatar.read_bytes() == original
    avatar.unlink()
    assert c.post(url + "/compile").status_code == 409
    assert not avatar.exists()
    ok(c.put(url, json={**ok(c.get(url)), "title": "Sea"}))
    result = campaigns.compile_campaign(ws, ws.cfg, slug)
    assert "placeholder" in result["warnings"][0]
    ok(c.delete(url))
    assert (
        Path(result["card_png_path"]).exists()
        and Path(result["world_json_path"]).exists()
    )


def test_export_preserves_subtitle_with_safe_filename(studio):
    ws, c = studio
    story = cast_story(c)
    url = ROOT + "/" + story["id"]
    title = "Expedition: The Last Crossing"
    ok(c.put(url, json={**story, "title": title}))
    result = ok(c.post(url + "/compile"))
    assert Path(result["card_png_path"]) == ws.cfg.st_chars_dir / (story["id"] + ".png")
    assert (
        json.loads(Path(result["card_json_path"]).read_bytes())["data"]["name"] == title
    )
    ok(c.delete(url + "?remove_exports=true"))
    assert not Path(result["card_png_path"]).exists()


def test_export_rollback_rename_and_external_edits(studio, monkeypatch):
    ws, c = studio
    story = cast_story(c)
    slug = story["id"]
    url = ROOT + "/" + slug
    paths = campaigns.export_paths(ws.cfg, slug, story["title"])

    def fail_on_world(path, content):
        if path == paths["world_json_path"]:
            raise PermissionError("World is locked")
        config.atomic(path, content)

    with monkeypatch.context() as patch:
        patch.setattr(campaigns, "atomic", fail_on_world)
        assert c.post(url + "/compile").status_code == 422
        assert not any(p.exists() for p in paths.values())
        assert ok(c.get(url)) == story
    ok(c.post(url + "/compile"))
    cards.save(ws.cfg, story["title"], cards.blank(story["title"]), create=True)
    assert c.post(url + "/compile").status_code == 409
    ok(c.put(url, json={**ok(c.get(url)), "title": "Renamed"}))
    new = ok(c.post(url + "/compile"))
    assert Path(new["card_png_path"]).is_file()
    assert not paths["card_png_path"].exists()
    paths["world_json_path"].write_text("External edit")
    assert c.delete(url + "?remove_exports=true").status_code == 409
    assert paths["world_json_path"].read_text() == "External edit"
    assert ok(c.get(url))["title"] == "Renamed"


def test_routed_passes_and_prompt_overrides(studio, monkeypatch):
    ws, c = studio
    story = cast_story(c)
    url = ROOT + "/" + story["id"]
    calls = []
    monkeypatch.setattr(
        config,
        "local_prompts",
        lambda: dict(campaign_tiein_prompt="Integrate", campaign_pass4_prompt="Polish"),
    )

    async def complete(provider, task, prompt, schema):
        calls.append((provider.id, task))
        ctx = json.loads(prompt)
        assert "relationship_profile" in ctx["cast"]["role_1"]
        return campaigns.mock_integration(
            ctx["story"], campaigns.resolve_cast(ws.cfg, ctx["story"]), task == "Polish"
        )

    monkeypatch.setattr(campaigns.llm_provider, "complete_json", complete)
    monkeypatch.setattr(ws, "mock", False)
    ok(c.post(url + "/cast/integrate"))
    ok(c.post(url + "/refine"))
    assert calls == [("devin_cli_astra", "Integrate"), ("local_gemma4", "Polish")]
