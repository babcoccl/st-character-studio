import pytest
from fastapi.testclient import TestClient

from app import cards, comfy, datasets, wardrobe
from app.config import Settings, Workspace, atomic
from app.main import create_app
from test_workbench import check_avatar, run

BASE = "/api/characters/Elena"
CAST = BASE + "/casting"


@pytest.fixture
def studio(tmp_path):
    ws = Workspace(tmp_path, mock=True)
    with TestClient(create_app(ws)) as client:
        yield ws, client


def test_catalog_index_and_cache(studio, tmp_path):
    ws, client = studio
    assert client.get("/api/system/health").json()["paths"]["wardrobe_catalog_path"]
    path = "/api/wardrobe-catalog"
    result = client.get(path).json()
    assert result["total"] == 3
    assert result["categories"] == ["Collegiate & bookish", "Coastal & resort"]
    first = result["collections"][0]
    assert first["number"] == "001" and first["name"] == "Paperbacks & Espresso"
    assert "outfits" not in first and "lingerie" not in first
    assert client.get(path + "/0").status_code == 404
    for query in ("espresso", "CHESTNUT", "striped"):
        assert client.get(path, params={"q": query}).json()["collections"] == [first]
    assert client.get(path, params={"category": first["category"]}).json()["total"] == 2
    row = client.get(path + "/1").json()
    assert len(row["outfits"]) == first["outfit_count"] == 5
    assert len(row["lingerie"]) == first["lingerie_count"] == 5

    cfg = Settings(cards_dir=tmp_path)
    assert (
        cfg.wardrobe_catalog_path == tmp_path / "wardrobe_catalog/wardrobe_catalog.json"
    )
    cfg.wardrobe_catalog_path.parent.mkdir()
    cfg.wardrobe_catalog_path.write_bytes(ws.cfg.wardrobe_catalog_path.read_bytes())
    assert wardrobe.get_collection(cfg, 1)["name"] == "Collection #001"
    cfg.wardrobe_catalog_path.with_name("wardrobe_index.md").write_text(
        "## Books\n| 001 | Library |"
    )
    assert wardrobe.get_collection(cfg, 1)["name"] == "Library"
    assert wardrobe.get_collection(cfg, 2)["category"] == "Uncategorized"
    draw = wardrobe.sample_wardrobe(
        ws.cfg, categories=["Coastal & resort"], outfit_count=0, lingerie_count=2
    )
    assert draw["collection_id"] == 3
    assert len(draw["wardrobe_profile"]["lingerie"]) == 2
    assert len(draw["wardrobe_profile"]["outfits"]) == 5


def test_replace_append_and_sync(studio):
    ws, client = studio
    url = BASE + "/wardrobe/apply-catalog"
    original = client.get(BASE + "/avatar").content
    result = client.post(
        url,
        json=dict(
            collection_id=1, mode="replace", outfit_indices=[1], lingerie_indices=[2]
        ),
    )
    profile = result.json()["data"]["extensions"]["wardrobe_profile"]
    assert len(profile["outfits"]) == len(profile["lingerie"]) == 1
    assert "N/A" not in comfy.signature_outfit(result.json())
    result = client.post(
        url,
        json=dict(collection_id=2, mode="append", sample_outfits=2, sample_lingerie=3),
    )
    updated = result.json()["data"]["extensions"]["wardrobe_profile"]
    assert updated["outfits"][0] == profile["outfits"][0]
    assert len(updated["outfits"]) == 3 and len(updated["lingerie"]) == 4
    check_avatar(ws, "Elena", original)
    assert (
        client.post(
            url, json=dict(collection_id=2, mode="replace", outfit_indices=[-1])
        ).status_code
        == 422
    )
    assert client.get(BASE).json() == result.json()


@pytest.mark.parametrize("bottom", ["N/A (one-piece dress)", "NA", "none", " None "])
def test_dress(bottom):
    outfit = dict(
        top="Polo dress", bottom=bottom, footwear="Loafers", vibe="Sunny garden"
    )
    card = cards.blank("Model")
    card["data"]["extensions"]["wardrobe_profile"]["outfits"] = [outfit]
    assert (
        comfy.signature_outfit(card)
        == comfy.format_outfit(outfit)
        == "Polo dress and Loafers"
    )
    assert comfy.format_outfit(dict(bottom="Navy skirt")) == "Navy skirt"
    prompt = comfy.outfit_lookbook_prompt(card, outfit, 1)
    assert "35mm" in prompt and "Sunny garden" in prompt and bottom not in prompt


def test_gallery_lifecycle(studio, monkeypatch):
    ws, client = studio
    render = comfy.render
    calls = []

    async def capture(*args, **kwargs):
        calls.append((args, kwargs))
        return await render(*args, **kwargs)

    monkeypatch.setattr(comfy, "render", capture)
    assign = BASE + "/wardrobe/apply-catalog"
    client.post(assign, json=dict(collection_id=1, mode="replace")).raise_for_status()
    run(
        client,
        "characters/Elena/casting/faces",
        count=3,
        visual_profile=dict(core_visual="Silver hair"),
    )
    faces = client.get(CAST).json()["faces"]
    assert len({f["seed"] for f in faces}) == 3
    assert "Silver hair" in calls[0][0][4]
    assert client.get(faces[1]["url"] + "?thumb=true").is_success
    assert client.get(CAST + "/image/manifest.json").status_code == 400
    client.post(CAST + "/faces/face_01/select").raise_for_status()
    run(client, "characters/Elena/casting/outfits", outfit_indices=[0, 1])
    assert calls[-1][0][3] == "stage1" and calls[-1][0][7].name == "face_01.png"
    assert calls[-1][1]["width"] == 832 and calls[-2][1]["width"] == 896
    assert "N/A" not in calls[-1][0][4]
    changed = client.post(CAST + "/faces/face_02/select").json()
    check_avatar(ws, "Elena", client.get(faces[1]["url"]).content)
    assert all(i["stale"] for i in changed["outfits"])
    assert client.delete(CAST + "/faces/face_02").status_code == 409
    assert client.delete(CAST + "/faces/face_01").is_success
    run(client, "characters/Elena/casting/outfits", rerender_all=True)
    shots = client.get(CAST).json()["outfits"]
    assert len(shots) == 2 and all(
        not s["stale"] and s["face_id"] == "face_02" for s in shots
    )
    assert calls[-1][0][7].name == "face_02.png"
    sent = client.post(CAST + "/outfits/outfit_01/promote-stage1").json()
    path = datasets.folder(ws.cfg, "Elena", "stage1") / sent["filename"]
    assert path.read_bytes() == client.get(shots[1]["url"]).content
    assert "polo dress" in path.with_suffix(".txt").read_text()
    client.post(assign, json=dict(collection_id=3, mode="replace")).raise_for_status()
    assert all(i["outfit_changed"] for i in client.get(CAST).json()["outfits"])
    run(client, "characters/Elena/casting/outfits", outfit_index=0)
    assert [s["stale"] for s in client.get(CAST).json()["outfits"]] == [False, True]
    run(client, "characters/Elena/casting/outfits", outfit_index=1)
    for merged in (False, True):
        if merged:
            client.post("/api/datasets/Elena/merge-v2").raise_for_status()
        run(
            client,
            "datasets/Elena/generate/stage1",
            frame_index=shots[1]["seed"],
            stem=("s1_" if merged else "") + path.stem,
            merged=merged,
        )
        assert shots[1]["caption"] in calls[-1][0][4]
        assert calls[-1][1]["width"] == 832
    assert client.delete(BASE).is_success
    assert not (ws.data / "casting/elena").exists()


def test_repair_invalid_avatar_filename(studio):
    ws, client = studio
    card = client.get(BASE).json()
    cards.visual(card)["avatar_file"] = "Elena.jpg"
    atomic(ws.cfg.cards_dir / "Elena.json", card)
    cards.visual(card)["avatar_file"] = "Elena.png"
    client.put(BASE + "?sync_png=true", json=card).raise_for_status()
    assert client.get(BASE + "/avatar").is_success


def test_avatar_filename_change_invalidates_selection(studio, monkeypatch):
    ws, client = studio
    client.post(
        BASE + "/wardrobe/apply-catalog", json=dict(collection_id=1, mode="replace")
    ).raise_for_status()
    run(client, "characters/Elena/casting/faces", count=1)
    client.post(CAST + "/faces/face_01/select").raise_for_status()
    run(client, "characters/Elena/casting/outfits", count=1)
    card = client.get(BASE).json()
    original = cards.avatar(ws.cfg, card)
    cards.visual(card)["avatar_file"] = original.name.swapcase()
    if cards.avatar(ws.cfg, card).is_file():
        client.put(BASE, json=card).raise_for_status()
        gallery = client.get(CAST).json()
        assert gallery["selected_face_id"] == "face_01"
        assert not gallery["outfits"][0]["stale"]
    cards.visual(card)["avatar_file"] = "Alternate.png"
    assert client.put(BASE + "?sync_png=true", json=card).status_code == 404
    assert client.get(CAST).json()["selected_face_id"] == "face_01"

    alternate = cards.avatar(ws.cfg, card)
    alternate.write_bytes(client.get("/api/characters/Amara/avatar").content)
    client.put(BASE, json=card).raise_for_status()
    gallery = client.get(CAST).json()
    assert gallery["selected_face_id"] is None and gallery["outfits"][0]["stale"]

    render = comfy.render

    async def check_reference(*args, **kwargs):
        assert args[7] == alternate
        return await render(*args, **kwargs)

    monkeypatch.setattr(comfy, "render", check_reference)
    run(client, "characters/Elena/casting/outfits", rerender_all=True)
    assert not client.get(CAST).json()["outfits"][0]["stale"]
    cards.visual(card)["avatar_file"] = "Elena.png"
    client.put(BASE + "?sync_png=true", json=card).raise_for_status()
    assert client.get(CAST).json()["outfits"][0]["stale"]


def test_first_promotion_creates_stage1_recipe(studio):
    ws, client = studio
    key = "Amara"
    client.post(
        "/api/characters/Amara/wardrobe/apply-catalog",
        json=dict(collection_id=1, mode="replace"),
    ).raise_for_status()
    run(client, "characters/Amara/casting/outfits", count=2)
    path = datasets.folder(ws.cfg, key, "stage1")
    recipe = path.parent / (path.name + "_zit.yaml")
    assert not path.exists()
    endpoint = "/api/characters/Amara/casting/outfits/"
    client.post(endpoint + "outfit_00/promote-stage1").raise_for_status()
    trigger = cards.visual(cards.read(ws.cfg, key))["trigger_word"]
    assert recipe.read_text() == datasets.training(path.name, trigger, False)
    recipe.write_text("custom recipe")
    client.post(endpoint + "outfit_01/promote-stage1").raise_for_status()
    assert recipe.read_text() == "custom recipe"


def test_batch_grades_saved_character_when_lookbook_fails(studio, monkeypatch):
    _, client = studio
    render = comfy.render

    async def portraits_only(*args, **kwargs):
        if args[3] == "stage1":
            raise ValueError("ReActor unavailable")
        return await render(*args, **kwargs)

    monkeypatch.setattr(comfy, "render", portraits_only)
    batch = run(client, "drafter/batch", count=1, wardrobe_source="catalog")
    item = batch["items"][0]
    assert item["status"] == "completed"
    assert item["run_id"] and item["overall"] is not None
    assert "ReActor unavailable" in item["error"]


@pytest.mark.parametrize("mode,looks", [("during_batch", 2), ("after_face_pick", 0)])
def test_batch_catalog(studio, mode, looks):
    ws, client = studio
    batch = run(
        client,
        "drafter/batch",
        count=2,
        wardrobe_source="catalog",
        wardrobe_collection_ids=[1, 3],
        wardrobe_outfit_count=3,
        wardrobe_lingerie_count=2,
        face_count=3,
        outfit_preview_count=2,
        outfit_preview_mode=mode,
        run_grader=False,
    )
    items = client.get("/api/drafter/batches/" + batch["batch_id"]).json()["items"]
    assert {item["wardrobe_collection"]["id"] for item in items} == {1, 3}
    for item in items:
        assert item["status"] == "completed", item
        assert item["face_count"] == 3 and item["outfit_preview_count"] == looks
        gallery = client.get("/api/characters/" + item["name"] + "/casting").json()
        assert gallery["selected_face_id"] == "face_01"
        assert all(s["face_id"] == "face_01" for s in gallery["outfits"])
        card = cards.read(ws.cfg, item["name"])
        ext = card["data"]["extensions"]
        assert ext["story_arc"][0]["title"] == "Map"
        source = wardrobe.get_collection(ws.cfg, item["wardrobe_collection"]["id"])
        for field, size in (("outfits", 3), ("lingerie", 2)):
            values = ext["wardrobe_profile"][field]
            assert len(values) == size and all(v in source[field] for v in values)
