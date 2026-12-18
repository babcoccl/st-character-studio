import base64
import json
import os
import time

import pytest
import yaml
from fastapi.testclient import TestClient

from app import cards, comfy, datasets, llm
from app.config import FIXTURES, Workspace, atomic
from app.main import create_app


@pytest.fixture
def studio(tmp_path):
    ws = Workspace(tmp_path, True)
    with TestClient(create_app(ws)) as client:
        yield ws, client


def wait(client, response):
    assert response.is_success, response.text
    for _ in range(100):
        result = client.get("/api/jobs/" + response.json()["job_id"]).json()
        if result["status"] == "completed":
            assert result["current"] == result["total"]
            return result["result"]
        assert result["status"] != "failed", result
        time.sleep(0.05)
    pytest.fail("Job timed out")


def test_transient_windows_lock(tmp_path, monkeypatch):
    path = tmp_path / "avatar.png"
    path.write_bytes(b"original")
    replace = os.replace
    attempts = []

    def locked_once(source, dest):
        attempts.append(source)
        assert path.read_bytes() == b"original"
        if len(attempts) == 1:
            error = PermissionError()
            error.winerror = 5
            raise error
        replace(source, dest)

    monkeypatch.setattr(os, "replace", locked_once)
    atomic(path, b"updated")
    assert path.read_bytes() == b"updated"
    assert len(attempts) == 2 and not attempts[0].exists()


def test_roundtrip(studio):
    ws, c = studio
    url = "/api/characters/Elena"
    card = c.get(url).json()
    d = card["data"]
    ext = d["extensions"]
    for target in [card, d, ext, d["character_book"]]:
        target["unknown"] = {"new": ["á", 1, False]}
    ext["visual_profile"]["core_visual"] = "painter"
    assert c.put(url, json=card).is_success
    raw = json.loads((ws.cfg.cards_dir / "Elena.json").read_bytes())
    d = raw["data"]
    ext = d["extensions"]
    assert list(d)[: len(cards.ORDER)] == cards.ORDER
    assert list(ext)[: len(cards.EXT)] == cards.EXT
    assert ext["sd_character_prompt"]["positive"] == "Elena Moreau is a painter"
    for target in [raw, d, ext, d["character_book"]]:
        assert target["unknown"] == card["unknown"]
    assert c.post(url + "/sync-png").is_success
    assert c.post(url + "/sync-png").is_success
    chunks = list(cards.chunks(c.get(url + "/avatar").content))
    assert [x for x in chunks if x[0] == b"IDAT"] == [
        x
        for x in cards.chunks((FIXTURES / "Elena.png").read_bytes())
        if x[0] == b"IDAT"
    ]
    assert sum(x[0] == b"tEXt" for x in chunks) == 2
    for i, key in enumerate([b"chara", b"ccv3"]):
        name, encoded = chunks[-3 + i][1].split(b"\0")
        assert name == key
        assert json.loads(base64.b64decode(encoded)) == dict(
            raw, spec=f"chara_card_v{i + 2}", spec_version=f"{i + 2}.0"
        )


def test_lint_and_paths(studio):
    ws, c = studio
    card = cards.read(ws.cfg, "Elena")
    card["data"]["description"] = "{{pick::a::b"
    card["data"]["character_book"]["entries"][0]["keys"] = []
    cards.visual(card)["core_visual"] = "person with hazel eyes"
    assert len(c.post("/api/lint", json=card).json()) >= 4
    cards.visual(card)["avatar_file"] = "../test.png"
    assert c.put("/api/characters/Elena", json=card).status_code == 400
    assert (
        c.post(
            "/api/characters/Elena/avatar", files={"file": ("a.png", b"invalid")}
        ).status_code
        == 422
    )


def test_pairs(studio):
    ws, c = studio
    path = datasets.folder(ws.cfg, "Elena", "stage1")
    base = "/api/datasets/Elena"
    assert c.delete(base + "/stage1/item/000").is_success
    for suffix in [".png", ".txt"]:
        assert not (path / ("000" + suffix)).exists()
        assert list((path / ".trash").glob("*/000" + suffix))
    assert c.post(base + "/stage1/undo").json() == "000"
    assert (path / "000.png").exists() and (path / "000.txt").exists()
    assert c.post(base + "/merge-v2").is_success
    folder = path.parent / "elena_v2"
    assert len(list(folder.glob("s1_*.png"))) == 4
    assert len(list(folder.glob("s2_*.png"))) == 2
    assert all(p.with_suffix(".txt").exists() for p in folder.glob("*.png"))
    config = yaml.safe_load((path.parent / "elena_v2_zit.yaml").read_bytes())["config"][
        "process"
    ][0]
    assert config["train"]["steps"] == 1000 and config["train"]["lr"] == 0.00012
    assert config["save"]["save_every"] == 250 and len(config["sample"]["prompts"]) == 3
    (path / "000.txt").unlink()
    assert c.post(base + "/merge-v2").status_code == 409
    assert (folder / "s1_000.txt").exists()


def test_render_and_reroll(studio):
    ws, c = studio
    base = "/api/datasets/Elena"
    path = datasets.folder(ws.cfg, "Elena", "stage1")
    old = (path / "001.png").read_bytes()
    atomic(path / "000.txt", "edited")
    wait(c, c.post(base + "/generate/stage1", json={"frame_index": 0, "seed": 42}))
    assert (path / "000.txt").read_text() == "edited" and (
        path / "001.png"
    ).read_bytes() == old
    job = yaml.safe_load((path.parent / "elena_zit.yaml").read_bytes())["config"][
        "process"
    ][0]
    assert job["train"]["steps"] == 900 and job["save"]["save_every"] == 300
    wait(c, c.post(base + "/generate/stage2", json={"count": 2}))
    wait(c, c.post(base + "/generate/portrait", json={}))
    assert c.post("/api/characters/Elena/avatar").is_success


@pytest.mark.parametrize(
    "stage,denoise", [("stage1", 0.22), ("stage2", 0.28), ("portrait", 0.30)]
)
def test_graph(studio, stage, denoise):
    ws, _ = studio
    graph = comfy.graph(
        ws.cfg, stage, "text", 17, comfy.Render(lora="sample"), "input.png"
    )
    nodes = {v["class_type"]: v["inputs"] for v in graph.values()}
    assert nodes["FaceDetailer"]["denoise"] == denoise
    assert ("ReActorFaceSwap" in nodes) == (stage == "stage1")
    assert ("LoraLoaderModelOnly" in nodes) == (stage == "stage2")
    assert nodes["FaceDetailer"]["model"] == nodes["KSampler"]["model"]


def test_playtest(studio, monkeypatch):
    ws, c = studio
    ws.cfg.routing.grader_provider_id = "devin_cli_astra"
    calls = []
    original = llm.ask

    async def record(*args):
        calls.append(args)
        return await original(*args)

    monkeypatch.setattr(llm, "ask", record)
    (uid,) = wait(
        c,
        c.post(
            "/api/grader/run", json={"characters": ["Elena"], "persona": "Be patient"}
        ),
    )
    run = c.get("/api/grader/runs/" + uid).json()
    assert len(run["turns"]) == 8 and len(calls) == 17
    assert all(call[0][1] == "local_gemma4" for call in calls[:-1])
    assert calls[-1][0][1] == "devin_cli_astra"
    for call in calls[1:-1:2]:
        assert not llm.LEAK.search(call[2][0]["content"])
    assert "Take decisive initiative" in calls[-2][2][0]["content"]
    assert run["turns"][0]["lore"]
    assert [r["weight"] for r in run["rules"]] == [4, 3, 2]
    assert calls[-1][4]["additionalProperties"] is False
    assert run["overall"] == round(
        10 * sum(w * run["scores"][k] for k, w in llm.WEIGHTS.items()), 2
    )
    assert c.get("/api/characters").json()[1]["score"] == run["overall"]


def test_draft(studio):
    ws, c = studio
    body = dict(brief="A mystery", profile=0)
    for i in range(1, 5):
        response = c.post(f"/api/drafter/step/{i}", json=body)
        assert response.is_success, response.text
        if i == 1:
            body["concept"] = response.json()["concepts"][0]
        elif i < 4:
            body["card"] = response.json()["card"]
        else:
            for change in response.json()["proposed_changes"]:
                target = body["card"]
                *path, last = change["path"].split(".")
                for k in path:
                    target = target[int(k)] if isinstance(target, list) else target[k]
                assert target[last] == change["before"]
                target[last] = change["after"]
    assert len(body["card"]["data"]["character_book"]["entries"]) == 6
    assert c.post("/api/drafter/portrait", json=body["card"]).is_success
    assert c.post("/api/drafter/commit?portrait=true", json=body["card"]).is_success
    assert c.post("/api/drafter/commit", json=body["card"]).status_code == 409
    assert c.get("/api/characters/Mira%20Vale/avatar").is_success


def test_config(studio):
    ws, c = studio
    config = c.get("/api/system/config").json()
    config["profiles"] = [dict(name="First", model="test", url="http://localhost:8000")]
    del config["llm_providers"]
    config["profiles"].append(
        dict(name="Second", key="fake", model="test", url="http://localhost:8001")
    )
    config["grading"] = 1
    config["cards_dir"] = "elsewhere"
    r = c.put("/api/system/config", json=config)
    assert r.is_success and "fake" not in r.text
    assert (
        ws.cfg.routing.grader_provider_id == "profile_1"
        and ws.cfg.cards_dir == ws.data / "cards"
    )
    assert ws.cfg.provider("devin_cli_astra").provider_type == "cli_command"
    assert ws.cfg.routing.drafter_pass_1_3_provider_id == "profile_0"
