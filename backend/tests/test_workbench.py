import base64
import json
import time

import pytest
from fastapi.testclient import TestClient

from app import cards, comfy, draft, llm
from app.config import Workspace, atomic
from app.main import create_app
from test_batch import wait_job


@pytest.fixture
def studio(tmp_path):
    ws = Workspace(tmp_path, mock=True)
    with TestClient(create_app(ws)) as client:
        yield ws, client


def start(client, path, **body):
    response = client.post("/api/" + path, json=body)
    assert response.is_success, response.text
    return response.json()["job_id"]


def run(client, path, **body):
    job = wait_job(client, start(client, path, **body))
    assert job["status"] == "completed", job
    return job["result"]


def test_history_joins_latest_grade_without_replacing_original(studio, monkeypatch):
    ws, client = studio
    history = "/api/drafter/batches"
    assert client.get(history).json() == []
    first = run(client, "drafter/batch", count=1, run_portrait=False)
    first_url = history + "/" + first["batch_id"]
    original = first["items"][0]
    name = original["name"]
    saved = ws.data / "batch_runs" / (first["batch_id"] + ".json")
    assert json.loads(saved.read_bytes()) == first
    assert json.loads((ws.data / "batch_latest.json").read_bytes()) == first
    assert client.get(first_url).json()["items"][0]["grade_count"] == 1

    ask = llm.ask

    async def lower_voice(*args):
        answer = await ask(*args)
        if isinstance(answer, dict) and "scores" in answer:
            answer["scores"]["voice"] -= 2
        return answer

    monkeypatch.setattr(llm, "ask", lower_voice)
    (uid,) = run(client, "grader/run", characters=[name], persona="Be patient")
    report = client.get("/api/grader/runs/" + uid).json()
    latest = client.get("/api/drafter/batch/latest").json()["latest"]["items"][0]
    assert latest == client.get(first_url).json()["items"][0]
    assert latest["grade_count"] == 2
    assert latest["initial_run_id"] == original["run_id"] != uid
    assert latest["initial_overall"] == original["overall"] > report["overall"]
    assert latest["latest_run_id"] == uid
    assert latest["latest_scores"] == report["scores"]
    assert latest["latest_overall"] == report["overall"]
    assert json.loads(saved.read_bytes()) == first

    second = run(client, "drafter/batch", count=1, run_portrait=False, run_grader=False)
    assert client.put(first_url + "/keep", json={"name": name, "kept": True}).is_success
    newest, earlier = client.get(history).json()
    assert newest["batch_id"] == second["batch_id"]
    assert newest["avg_score"] is None
    assert earlier["batch_id"] == first["batch_id"]
    assert earlier["avg_score"] == report["overall"]
    assert earlier["kept_count"] == 1
    assert client.get(first_url).json()["items"][0]["kept"]
    assert client.delete("/api/characters/" + name).is_success
    deleted = client.get(first_url).json()["items"][0]
    assert deleted["deleted"] and not deleted["exists"] and not deleted["kept"]
    assert client.get(history).json()[1]["avg_score"] is None
    assert (
        client.get("/api/drafter/batch/latest").json()["latest"]["batch_id"]
        == second["batch_id"]
    )
    # A second installation process can reopen both runs, even after a name is reused.
    assert client.post("/api/characters", params={"name": name}).is_success
    with TestClient(create_app(ws)) as restarted:
        assert restarted.get(first_url).json()["items"][0]["deleted"]
        assert restarted.get(history + "/missing").status_code == 404
        assert restarted.get(history + "/bad%5Cpath").status_code == 400


def test_reused_name_starts_ungraded_and_gets_only_its_own_runs(studio, monkeypatch):
    ws, client = studio
    original = run(client, "drafter/batch", count=1, run_portrait=False)
    name = original["items"][0]["name"]
    assert client.delete("/api/characters/" + name).is_success
    step = draft.step

    async def reuse_name(ws, cfg, index, request):
        result = await step(ws, cfg, index, request)
        if index == 1:
            result["concepts"] = [dict(result["concepts"][0], name=name)]
        return result

    monkeypatch.setattr(draft, "step", reuse_name)
    batch = run(client, "drafter/batch", count=1, run_portrait=False, run_grader=False)
    url = "/api/drafter/batches/" + batch["batch_id"]
    item = client.get(url).json()["items"][0]
    assert item["name"] == name and item["exists"]
    assert item["grade_count"] == 0 and item["latest_run_id"] is None
    assert client.get("/api/drafter/batches").json()[0]["avg_score"] is None
    row = next(p for p in client.get("/api/characters").json() if p["name"] == name)
    assert row["score"] is None

    (uid,) = run(client, "grader/run", characters=[name], persona="Witty")
    cfg = ws.cfg
    ws.cfg = other_roster(ws)
    assert client.post("/api/characters", params={"name": name}).is_success
    run(client, "grader/run", characters=[name], persona="Other roster")
    ws.cfg = cfg
    item = client.get(url).json()["items"][0]
    assert item["grade_count"] == 1 and item["latest_run_id"] == uid
    assert item["initial_run_id"] is None
    assert len(client.get("/api/grader/runs").json()) == 2


def other_roster(ws):
    return ws.cfg.model_copy(
        update=dict(
            cards_dir=ws.data / "other_cards",
            st_chars_dir=ws.data / "other_avatars",
        )
    )


def test_archived_batch_only_targets_its_original_cards_folder(studio):
    ws, client = studio
    original = ws.cfg
    history = "/api/drafter/batches"
    batch = run(client, "drafter/batch", count=1, run_portrait=False, run_grader=False)
    name = batch["items"][0]["name"]
    url = history + "/" + batch["batch_id"]
    ws.cfg = other_roster(ws)
    assert client.post("/api/characters", params={"name": name}).is_success
    assert client.get(history).json() == []
    assert client.get("/api/drafter/batch/latest").json()["latest"] is None
    assert client.get(url).status_code == 404
    assert client.put(url + "/keep", json=dict(name=name, kept=True)).status_code == 404
    card = "/api/characters/" + name
    assert (
        client.delete(card, params={"batch_id": batch["batch_id"]}).status_code == 404
    )
    assert client.get(card).is_success
    assert client.delete(card).is_success
    run(client, "drafter/batch", count=1, run_grader=False, run_portrait=False)
    ws.cfg = original
    assert client.get(url).json()["items"][0]["exists"]
    assert client.get(history).json()[0]["saved_count"] == 1
    latest = client.get("/api/drafter/batch/latest").json()["latest"]
    assert latest["batch_id"] == batch["batch_id"]
    assert client.delete(card, params={"batch_id": batch["batch_id"]}).is_success
    assert client.get(url).json()["items"][0]["deleted"]


def test_legacy_snapshot_waits_for_its_cards_folder(tmp_path):
    ws = Workspace(tmp_path, mock=True)
    original = ws.cfg
    cards.save(original, "Tess", cards.blank("Tess"))
    atomic(
        ws.data / "batch_latest.json",
        dict(
            job_id="previous",
            status="completed",
            requested=1,
            started="2024-02-03T17:00:00+00:00",
            items=[dict(name="Tess", status="completed")],
        ),
    )
    ws.cfg = other_roster(ws)
    history = "/api/drafter/batches"
    latest = "/api/drafter/batch/latest"
    with TestClient(create_app(ws)) as client:
        assert client.get(latest).json()["latest"] is None
        assert client.get(history).json() == []
        assert client.get(history + "/previous").status_code == 404
        run(client, "drafter/batch", count=1, run_grader=False, run_portrait=False)
        other = ws.cfg
        ws.cfg = original
        assert client.get(latest).json()["latest"]["batch_id"] == "previous"
        assert client.get(history + "/previous").json()["items"][0]["exists"]
        ws.cfg = other
        cards.save(other, "Tess", cards.blank("Tess"))
        assert client.get(history + "/previous").status_code == 404


@pytest.mark.parametrize(
    "items",
    [
        [],
        [dict(name="Elena", status="failed")],
        [dict(name="Elena", status="completed", deleted=True)],
    ],
)
def test_legacy_run_without_surviving_cards_needs_a_folder_id(studio, items):
    ws, client = studio
    original = ws.cfg
    batch = dict(batch_id="old", status="completed", requested=1, items=items)
    archive = ws.data / "batch_runs/old.json"
    atomic(archive, batch)
    history = "/api/drafter/batches"
    ws.cfg = other_roster(ws)
    assert client.get(history).json() == []
    assert client.get("/api/drafter/batch/latest").json()["latest"] is None
    assert client.get(history + "/old").status_code == 404
    assert json.loads(archive.read_bytes()) == batch

    batch["roster_id"] = cards.roster_id(original)
    atomic(ws.data / "batch_latest.json", batch)
    assert client.get(history).json() == []
    ws.cfg = original
    assert client.get(history + "/old").json()["batch_id"] == "old"


@pytest.mark.parametrize("tagged_latest", [False, True])
def test_untagged_archives_preserve_kept_cards(tmp_path, tagged_latest):
    ws = Workspace(tmp_path, mock=True)
    for day, name in [(1, "Julian"), (2, "Elena")]:
        batch = dict(
            batch_id=name,
            status="completed",
            requested=1,
            started=f"2024-02-0{day}T17:00:00+00:00",
            items=[dict(name=name, status="completed", kept=True)],
        )
        atomic(ws.data / "batch_runs" / (name + ".json"), batch)
    if tagged_latest:
        batch["roster_id"] = cards.roster_id(ws.cfg)
    atomic(ws.data / "batch_latest.json", batch)

    history = "/api/drafter/batches"
    with TestClient(create_app(ws)) as client:
        assert client.get(history + "/Julian").json()["items"][0]["kept"]
        runs = client.get(history).json()
        assert [r["batch_id"] for r in runs] == ["Elena", "Julian"]
        assert all(r["kept_count"] == 1 for r in runs)
        assert client.get(history + "/Elena").json()["items"][0]["exists"]
        latest = json.loads((ws.data / "batch_latest.json").read_bytes())
        assert latest == json.loads((ws.data / "batch_runs/Elena.json").read_bytes())
        assert latest["roster_id"] == cards.roster_id(ws.cfg)


def test_legacy_snapshot_and_external_card_removal(tmp_path):
    ws = Workspace(tmp_path, mock=True)
    atomic(
        ws.data / "batch_latest.json",
        dict(
            job_id="legacy1",
            status="completed",
            requested=1,
            started="2024-02-03T17:00:00+00:00",
            items=[dict(name="Elena", status="completed", overall=None, run_id=None)],
        ),
    )
    with TestClient(create_app(ws)) as client:
        url = "/api/drafter/batches/legacy1"
        assert client.get(url).json()["items"][0]["exists"]
        run(client, "drafter/batch", count=1, run_grader=False, run_portrait=False)
        assert len(client.get("/api/drafter/batches").json()) == 2
        (ws.cfg.cards_dir / "Elena.json").unlink()
        item = client.get(url).json()["items"][0]
        assert item["deleted"] and not item["exists"]


def test_batch_launch_and_stop_follow_the_selected_cards_folder(studio):
    ws, client = studio
    original = ws.cfg
    other = other_roster(ws)
    latest = "/api/drafter/batch/latest"
    options = dict(count=3, run_portrait=False, run_grader=False)
    first = start(client, "drafter/batch", **options)
    assert client.get(latest).json()["active_job"]["job_id"] == first
    assert client.post("/api/drafter/batch", json=options).status_code == 409

    ws.cfg = other
    assert client.get(latest).json()["active_job"] is None
    second = start(client, "drafter/batch", **options)
    assert client.get(latest).json()["active_job"]["job_id"] == second
    ws.cfg = original
    assert client.get(latest).json()["active_job"]["job_id"] == first
    assert client.post("/api/jobs/" + first + "/cancel").is_success
    ws.cfg = other
    assert wait_job(client, first)["result"]["cancelled"]
    assert not wait_job(client, second)["result"]["cancelled"]
    for cfg, uid in [(original, first), (other, second)]:
        ws.cfg = cfg
        batch = client.get(latest).json()["latest"]
        assert batch["batch_id"] == uid
        assert all(item["exists"] for item in batch["items"])


def test_live_progress_keep_and_stop_survive_next_snapshot(studio):
    _, client = studio
    uid = start(client, "drafter/batch", count=3, run_portrait=False, run_grader=False)
    for _ in range(150):
        job = client.get("/api/jobs/" + uid).json()
        if job.get("position") == 2:
            break
        time.sleep(0.02)
    assert job["position"] == 2 and job["stage"] in (
        "Seeds",
        "Concept",
        "Profiles",
        "Prose",
        "Pass 4",
    )
    assert job["skipped"] == ["Portrait", "Grade"]
    assert client.post("/api/jobs/" + uid + "/cancel").is_success
    name = job["items"][0]["name"]
    url = "/api/drafter/batches/" + uid
    assert client.put(url + "/keep", json=dict(name=name, kept=True)).is_success
    assert wait_job(client, uid)["result"]["cancelled"]
    batch = client.get(url).json()
    assert len(batch["items"]) == 2 and batch["items"][0]["kept"]
    assert batch["status"] == "cancelled" and "stopped" in batch["logs"][-1]


def test_failed_grade_keeps_saved_character_available_for_retry(studio, monkeypatch):
    ws, client = studio

    async def fail(*args):
        raise ValueError("Judge unavailable")

    monkeypatch.setattr(llm, "grade", fail)
    run(client, "drafter/batch", count=1, run_portrait=False)
    item = client.get("/api/drafter/batch/latest").json()["latest"]["items"][0]
    assert item["error"] == "Judge unavailable"
    assert item["exists"] and not item["deleted"] and item["grade_count"] == 0
    (ws.cfg.cards_dir / (item["name"] + ".json")).unlink()
    removed = client.get("/api/drafter/batch/latest").json()["latest"]["items"][0]
    assert removed["deleted"] and not removed["exists"]


def check_avatar(ws, key, source):
    expected = cards.canonical(cards.read(ws.cfg, key))
    png = cards.avatar(ws.cfg, expected).read_bytes()
    chunks = list(cards.chunks(png))
    assert [chunk for kind, _, chunk in chunks if kind == b"IDAT"] == [
        chunk for kind, _, chunk in cards.chunks(source) if kind == b"IDAT"
    ]
    for label, version in ((b"chara", "2"), (b"ccv3", "3")):
        (payload,) = [
            data.partition(b"\0")[2]
            for kind, data, _ in chunks
            if kind == b"tEXt" and data.startswith(label + b"\0")
        ]
        assert json.loads(base64.b64decode(payload)) == dict(
            expected, spec=f"chara_card_v{version}", spec_version=version + ".0"
        )


def test_portrait_preview_live_overrides_and_lossless_apply(studio, monkeypatch):
    ws, client = studio
    url = "/api/characters/Elena"
    original = client.get(url).json()
    avatar = client.get(url + "/avatar").content
    rendered = []
    render = comfy.render

    async def capture(*args, **kwargs):
        rendered.append((args, kwargs))
        return await render(*args, **kwargs)

    monkeypatch.setattr(comfy, "render", capture)
    response = client.post(
        url + "/portrait/preview",
        json=dict(
            visual_profile=dict(
                core_visual="Short silver hair", body_signature="Broad shoulders"
            ),
            wardrobe_profile=dict(
                outfits=[dict(top="Red jacket", bottom="Blue jeans")]
            ),
            seed=0,
        ),
    )
    assert response.is_success, response.text
    preview = response.json()
    args, kwargs = rendered[0]
    assert args[1:4] == (True, "Elena", "portrait")
    assert "Short silver hair, Broad shoulders" in args[4]
    assert "Red jacket and Blue jeans" in args[4]
    assert args[5] == preview["seed"] == 0 and args[6] == comfy.Render()
    assert kwargs == {"face_hint": "Short silver hair"}
    temp = ws.data / "portraits" / cards.roster_id(ws.cfg) / "Elena_preview.png"
    png = client.get(preview["preview_url"]).content
    assert temp.read_bytes() == png
    assert client.get(url).json() == original
    assert client.get(url + "/avatar").content == avatar
    # Apply must embed the most recently saved card, never the render overrides.
    original["data"]["description"] = "Updated after rendering"
    assert client.put(url, json=original).is_success
    assert client.post(
        url + "/portrait/apply", params={"version": preview["version"]}
    ).is_success
    assert not temp.exists()
    assert client.post(url + "/portrait/apply").status_code == 404
    check_avatar(ws, "Elena", png)
    assert (
        client.get(url).json()["data"]["extensions"]["visual_profile"]
        == original["data"]["extensions"]["visual_profile"]
    )


def test_preview_and_delete_leave_other_dataset_portrait_intact(studio):
    ws, client = studio
    other = ws.data / "portraits" / "Elena_preview.png"
    atomic(other, b"existing dataset render")
    url = "/api/characters/Elena"
    preview = client.post(url + "/portrait/preview").json()
    assert other.read_bytes() == b"existing dataset render"
    assert client.delete(preview["preview_url"]).is_success
    assert client.delete(url).is_success
    assert other.read_bytes() == b"existing dataset render"


def test_portrait_reroll_stale_preview_and_discard(studio):
    ws, client = studio
    url = "/api/characters/Elena/portrait"
    avatar = (ws.cfg.st_chars_dir / "Elena.png").read_bytes()
    first = client.post(url + "/preview").json()
    second = client.post(url + "/preview", json=dict(seed=42)).json()
    assert second["version"] != first["version"]
    assert (
        client.post(url + "/apply", params={"version": first["version"]}).status_code
        == 409
    )
    assert client.delete(first["preview_url"]).status_code == 409
    assert client.delete(second["preview_url"]).is_success
    assert client.get(second["preview_url"]).status_code == 404
    assert (ws.cfg.st_chars_dir / "Elena.png").read_bytes() == avatar
    assert client.post(url + "/preview", json=dict(seed=-1)).status_code == 422
    assert client.post("/api/characters/bad%5Cpath/portrait/preview").status_code == 400


def test_surgical_tweak_revert_after_restart_preserves_later_edits(studio):
    ws, client = studio
    url = "/api/characters/Elena"
    (uid,) = run(client, "grader/run", characters=["Elena"], persona="Witty", turns=4)
    proposal = client.post(f"/api/grader/runs/{uid}/tweak", json={}).json()
    changes = proposal["proposed_changes"]
    card = client.get(url).json()
    before = card["data"]["post_history_instructions"]
    avatar = client.get(url + "/avatar").content
    applied = client.post(url + "/apply-tweak", json=dict(changes=changes))
    assert applied.json() == dict(can_revert=True, tweak_rounds=1)
    check_avatar(ws, "Elena", avatar)
    changed = client.get(url).json()
    assert changed["data"]["post_history_instructions"] == changes[0]["after"] != before
    assert (
        client.post(url + "/apply-tweak", json=dict(changes=changes)).status_code == 409
    )
    changed["data"]["description"] = "An independent revision"
    assert client.put(url + "?sync_png=true", json=changed).is_success
    with TestClient(create_app(ws)) as restarted:
        assert next(
            row
            for row in restarted.get("/api/characters").json()
            if row["name"] == "Elena"
        )["can_revert"]
        undo = restarted.post(url + "/revert-tweak")
        assert undo.json() == dict(can_revert=False, tweak_rounds=0)
        restored = restarted.get(url).json()
        assert restored["data"]["post_history_instructions"] == before
        assert restored["data"]["description"] == "An independent revision"
        check_avatar(ws, "Elena", avatar)
        assert restarted.post(url + "/revert-tweak").status_code == 409


def test_tweak_undo_is_independent_for_same_name_in_two_folders(studio):
    ws, client = studio
    first = ws.cfg
    second = other_roster(ws)
    url = "/api/characters/Elena"
    source = client.get(url).json()
    cards.save(second, "Elena", source, create=True)
    cards.sync(second, "Elena", client.get(url + "/avatar").content)
    before = source["data"]["description"]

    for cfg, text in [(first, "First roster"), (second, "Second roster")]:
        ws.cfg = cfg
        assert client.post(url + "/revert-tweak").status_code == 409
        edit = dict(path="data.description", before=before, after=text)
        response = client.post(url + "/apply-tweak", json=dict(changes=[edit]))
        assert response.json() == dict(can_revert=True, tweak_rounds=1)

    for cfg in (first, second):
        ws.cfg = cfg
        assert client.post(url + "/revert-tweak").is_success
        assert client.get(url).json()["data"]["description"] == before


def test_tweak_sync_failure_preserves_json_and_undo(studio, monkeypatch):
    ws, client = studio
    url = "/api/characters/Elena"
    edit = dict(
        path="data.description",
        before=client.get(url).json()["data"]["description"],
        after="First edit",
    )
    assert client.post(url + "/apply-tweak", json=dict(changes=[edit])).is_success
    assert (
        client.post(
            url + "/apply-tweak", json=dict(changes=[dict(edit, path="data.name")])
        ).status_code
        == 422
    )
    saved = (ws.cfg.cards_dir / "Elena.json").read_bytes()
    next_edit = dict(edit, before="First edit", after="Second edit")

    def fail_sync(*args):
        raise OSError("Avatar busy")

    with monkeypatch.context() as patch:
        patch.setattr(cards, "sync", fail_sync)
        assert (
            client.post(
                url + "/apply-tweak", json=dict(changes=[next_edit])
            ).status_code
            == 422
        )
        assert (ws.cfg.cards_dir / "Elena.json").read_bytes() == saved
    assert client.post(url + "/revert-tweak").is_success
    assert client.get(url).json()["data"]["description"] == edit["before"]
