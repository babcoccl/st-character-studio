import base64
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import cards, grader_history, llm
from app.config import Workspace, atomic
from app.main import create_app
from test_workbench import other_roster, run

RUNS = "/api/grader/runs"
UNDO = "/api/characters/Elena/undo-restore"


@pytest.fixture
def studio(tmp_path):
    ws = Workspace(tmp_path, mock=True)
    with TestClient(create_app(ws)) as client:
        yield ws, client


def grade(client, name="Elena"):
    (uid,) = run(
        client,
        "grader/run",
        characters=[name],
        persona="Witty",
        turns=2,
        relationship="fresh",
    )
    return uid


def test_input_captured_before_first_turn_and_legacy_reports(studio, monkeypatch):
    ws, client = studio
    original = cards.canonical(cards.read(ws.cfg, "Elena"))
    ask = llm.ask

    async def edit_during_grade(*args):
        cards.save(ws.cfg, "Elena", {"data": {"description": "Changed during grading"}})
        return await ask(*args)

    monkeypatch.setattr(llm, "ask", edit_during_grade)
    uid = grade(client)
    url = f"{RUNS}/{uid}"
    path = ws.data / "grader_snapshots" / f"{uid}.json"
    assert json.loads(path.read_bytes()) == original
    assert client.get(url).json()["has_snapshot"]
    (row,) = client.get(RUNS).json()
    assert row["exists"] and row["has_snapshot"] and "data" not in row
    assert (row["persona"], row["relationship_mode"], row["turns_count"]) == (
        "Witty",
        "fresh",
        2,
    )
    path.unlink()
    assert not client.get(RUNS).json()[0]["has_snapshot"]
    assert not client.get(url).json()["has_snapshot"]
    assert client.get(url + "/card-diff").status_code == 404
    assert client.post(url + "/restore").status_code == 404
    assert client.delete(url).is_success


def test_diff_restore_exact_json_preserve_current_portrait_and_undo(studio):
    ws, client = studio
    uid = grade(client)
    url = f"{RUNS}/{uid}"
    original = cards.canonical(cards.read(ws.cfg, "Elena"))
    assert client.get(url + "/card-diff").json()["identical"]
    changes = cards.read(ws.cfg, "Elena")
    data = changes["data"]
    data.update(
        description="An art restorer.",
        first_mes="Welcome.",
        alternate_greetings=["Hello!"],
    )
    data["extensions"]["escalation_profile"]["takeover_style"] = "Invite questions"
    data["extensions"]["later_field"] = {"added": True}
    cards.visual(changes)["avatar_file"] = "new.png"
    portrait = cards.avatar(ws.cfg, changes)
    Image.new("RGB", (20, 25), "navy").save(portrait)
    current = cards.save_and_sync(ws.cfg, "Elena", changes)
    other = grade(client)
    diff = client.get(url + "/card-diff").json()
    fields = {c["path"]: c for c in diff["changes"]}
    assert not diff["identical"]
    assert fields["data.description"]["before"] == data["description"]
    assert fields["data.description"]["after"] == original["data"]["description"]
    assert "data.extensions.escalation_profile.takeover_style" in fields
    assert "data.extensions.visual_profile" not in fields
    comparison = client.get(url + "/card-diff", params={"against": other}).json()
    description = next(
        c for c in comparison["changes"] if c["path"] == "data.description"
    )
    assert description["before"] == original["data"]["description"]
    assert description["after"] == data["description"]
    assert client.post(url + "/restore?revision=stale").status_code == 409
    assert client.post(
        url + "/restore", params={"revision": diff["revision"]}
    ).json() == dict(
        restored="Elena",
        from_run_id=uid,
        changed_count=len(fields),
        can_undo_restore=True,
    )

    def verify(expected):
        assert json.loads((ws.cfg.cards_dir / "Elena.json").read_bytes()) == expected
        with Image.open(portrait) as image:
            assert image.size == (20, 25) and image.getpixel((0, 0)) == (0, 0, 128)
            assert json.loads(base64.b64decode(image.info["chara"])) == expected

    cards.visual(original)["avatar_file"] = "new.png"
    verify(original)
    assert (ws.data / "grader_snapshots" / "pre_restore_Elena.json").is_file()
    assert client.delete(url).is_success
    assert client.post(UNDO).is_success
    verify(current)
    assert client.post(UNDO).status_code == 404


def test_failed_character_delete_preserves_undo_and_progress(studio, monkeypatch):
    ws, client = studio
    uid = grade(client)
    cards.save(ws.cfg, "Elena", {"data": {"description": "An art restorer."}})
    assert client.post(f"{RUNS}/{uid}/restore").is_success
    marker = grader_history.campaign_marker(ws, ws.cfg, "Elena")
    previous = marker.read_bytes()
    path = ws.cfg.cards_dir / "Elena.json"
    saved = path.read_bytes()
    unlink = type(path).unlink

    def locked(target, **kwargs):
        if target == path:
            raise PermissionError("Card is locked")
        return unlink(target, **kwargs)

    monkeypatch.setattr(type(path), "unlink", locked)
    response = client.delete("/api/characters/Elena")
    assert response.status_code == 422 and response.json()["detail"] == "Card is locked"
    assert path.read_bytes() == saved
    assert marker.read_bytes() == previous
    assert client.post(UNDO).is_success
    assert cards.read(ws.cfg, "Elena")["data"]["description"] == "An art restorer."


def test_restore_and_undo_without_a_portrait(studio):
    ws, client = studio
    assert client.post("/api/characters", params={"name": "Morgan"}).is_success
    original = cards.read(ws.cfg, "Morgan")
    avatar = cards.avatar(ws.cfg, original)
    assert not avatar.exists()
    uid = grade(client, "Morgan")
    cards.save(ws.cfg, "Morgan", {"data": {"description": "An astronomer."}})
    assert client.post(f"{RUNS}/{uid}/restore").is_success
    assert cards.read(ws.cfg, "Morgan") == original
    assert client.post("/api/characters/Morgan/undo-restore").is_success
    assert cards.read(ws.cfg, "Morgan")["data"]["description"] == "An astronomer."
    assert not avatar.exists()


def test_undo_survives_same_name_restore_in_another_roster(studio):
    ws, client = studio
    original = ws.cfg
    other = other_roster(ws)
    card = cards.read(original, "Elena")
    cards.save(other, "Elena", card, create=True)
    cards.sync(other, "Elena", cards.avatar(original, card).read_bytes())
    for cfg in (original, other):
        ws.cfg = cfg
        uid = grade(client)
        cards.save(cfg, "Elena", {"data": {"description": cfg.cards_dir.name}})
        assert client.post(f"{RUNS}/{uid}/restore").is_success

    for cfg in (original, other):
        ws.cfg = cfg
        assert client.post(UNDO).is_success
        assert cards.read(cfg, "Elena")["data"]["description"] == cfg.cards_dir.name


def test_missing_character_roster_scope_and_failed_sync(studio):
    ws, client = studio
    uid = grade(client)
    url = f"{RUNS}/{uid}"
    cfg = ws.cfg
    ws.cfg = other_roster(ws)
    assert client.post(url + "/restore").status_code == 404
    assert client.delete(url).status_code == 404
    ws.cfg = cfg
    card = cards.save(cfg, "Elena", {"data": {"description": "Newer text"}})
    cards.avatar(cfg, card).write_bytes(b"broken png")
    assert client.post(url + "/restore").status_code == 422
    assert cards.read(cfg, "Elena")["data"]["description"] == "Newer text"
    assert client.post(UNDO).status_code == 404
    assert client.delete("/api/characters/Elena").is_success
    assert client.post(url + "/restore").status_code == 404
    assert client.get(url + "/card-diff").status_code == 404
    assert client.delete(url).is_success
    assert not (ws.data / "grader_snapshots" / f"{uid}.json").exists()
    assert client.get(url).status_code == 404


def test_reused_name_cannot_restore_deleted_character(studio):
    ws, client = studio
    original = grade(client)
    (plain,) = run(client, "grader/run", characters=["Elena"], persona="Witty", turns=1)
    assert client.delete("/api/characters/Elena").is_success
    assert client.post("/api/characters", params={"name": "Elena"}).is_success
    replacement = cards.read(ws.cfg, "Elena")
    for uid in (original, plain):
        assert client.get(f"{RUNS}/{uid}/card-diff").status_code == 409
        assert client.post(f"{RUNS}/{uid}/restore").status_code == 409
    assert cards.read(ws.cfg, "Elena") == replacement
    assert client.post(UNDO).status_code == 404
    (new,) = run(client, "grader/run", characters=["Elena"], persona="Witty", turns=1)
    assert client.get(f"{RUNS}/{new}/card-diff").json()["identical"]
    assert client.get(f"{RUNS}/{original}/card-diff?against={new}").is_success


def test_cleanup_modes_and_preview(studio):
    ws, client = studio
    best, middle, latest = [grade(client) for _ in range(3)]
    orphan = grade(client, "Julian")
    assert client.delete("/api/characters/Julian").is_success
    path = ws.data / "grader_runs" / f"{best}.json"
    atomic(path, dict(json.loads(path.read_bytes()), overall=100))
    url = RUNS + "/cleanup"
    body = dict(mode="keep_latest", keep_per_character=1, character="Elena")
    for invalid in (0, 21):
        assert (
            client.post(url, json=dict(body, keep_per_character=invalid)).status_code
            == 422
        )
    preview = client.post(url, json=dict(body, dry_run=True)).json()
    assert preview == dict(deleted_count=1, deleted_ids=[middle], kept_count=3)
    assert len(llm.runs(ws)) == 4
    assert client.post(url, json=dict(body, expected_ids=[best])).status_code == 409
    assert client.post(url, json=body).json() == preview
    assert client.post(url, json=dict(body, preserve_best=False)).json()[
        "deleted_ids"
    ] == [best]
    assert client.post(url, json={"mode": "orphaned"}).json()["deleted_ids"] == [orphan]
    assert (
        client.post(url, json={"mode": "selected", "run_ids": [latest, latest]}).json()[
            "kept_count"
        ]
        == 0
    )
    assert not list((ws.data / "grader_snapshots").glob("*.json"))
    assert client.get("/api/characters/Elena").is_success


def test_pruned_original_still_allows_replay(studio):
    _, client = studio
    first = grade(client)
    scenario = client.get(f"{RUNS}/{first}").json()["scenario"]
    (second,) = run(client, "grader/run", **dict(scenario, replay_of=first))
    assert client.delete(f"{RUNS}/{first}").is_success
    report = client.get(f"{RUNS}/{second}").json()
    assert report["replay_source"] == second
    run(client, "grader/run", **dict(scenario, replay_of=report["replay_source"]))


@pytest.mark.parametrize("legacy", [False, True])
def test_cleanup_preserves_live_progress_and_replay_input(tmp_path, legacy):
    ws = Workspace(tmp_path, mock=True)

    def scene(client, mode, turns, replay_of=None):
        (uid,) = run(
            client,
            "grader/run",
            characters=["Elena"],
            persona="Curious",
            turns=turns,
            relationship=mode,
            replay_of=replay_of,
        )
        return client.get(f"{RUNS}/{uid}").json()

    with TestClient(create_app(ws)) as client:
        first = scene(client, "fresh", 8)
        latest = scene(client, "continue", 8)
        replay = scene(client, "continue", 1, latest["id"])
        live = latest["relationship"]["campaign"]
        assert live["memories"] and live != replay["relationship"]["campaign"]
        marker = grader_history.campaign_marker(ws, ws.cfg, "Elena")
        if legacy:
            marker.unlink()
            for path in (ws.data / "grader_runs").glob("*.json"):
                report = json.loads(path.read_bytes())
                del report["initial_campaign"]
                atomic(path, report)

        body = dict(mode="keep_latest", keep_per_character=1, preserve_best=False)
        preview = client.post(RUNS + "/cleanup", json=dict(body, dry_run=True)).json()
        assert set(preview["deleted_ids"]) == {first["id"], latest["id"]}
        assert marker.exists() != legacy
        assert client.post(RUNS + "/cleanup", json=body).json() == preview
        again = scene(client, "continue", 1, replay["id"])
        assert again["initial_campaign"] == first["relationship"]["campaign"]
        assert again["relationship"] == replay["relationship"]
        for report in (replay, again):
            assert client.delete(f"{RUNS}/{report['id']}").is_success
        assert client.get(RUNS).json() == []

    with TestClient(create_app(Workspace(tmp_path, mock=True))) as client:
        continued = scene(client, "continue", 1)
        assert continued["initial_campaign"] == live
        assert client.delete(f"{RUNS}/{continued['id']}").is_success
        assert (
            scene(client, "continue", 1)["initial_campaign"]
            == continued["relationship"]["campaign"]
        )


@pytest.mark.parametrize("legacy", [False, True])
def test_orphan_cleanup_resets_externally_deleted_character(studio, legacy):
    ws, client = studio
    scenario = dict(characters=["Elena"], persona="Curious", relationship="continue")
    (uid,) = run(client, "grader/run", **scenario)
    report = grader_history.report_path(ws, uid)
    original = json.loads(report.read_bytes())
    assert original["relationship"]["campaign"]["memories"]
    marker = grader_history.campaign_marker(ws, ws.cfg, "Elena")
    if legacy:
        marker.unlink()
        del original["initial_campaign"]
        atomic(report, original)
    card = cards.read(ws.cfg, "Elena")
    (ws.cfg.cards_dir / "Elena.json").unlink()
    url = RUNS + "/cleanup"
    preview = client.post(url, json=dict(mode="orphaned", dry_run=True)).json()
    assert preview["deleted_ids"] == [uid]
    assert (
        grader_history.character_lifetime(ws, ws.cfg, "Elena") == original["lifetime"]
    )
    assert (
        client.post(url, json=dict(mode="orphaned", expected_ids=[uid])).json()
        == preview
    )
    cards.save(ws.cfg, "Elena", card, create=True)
    (new,) = run(client, "grader/run", **scenario)
    replacement = client.get(f"{RUNS}/{new}").json()
    assert replacement["lifetime"] != original["lifetime"]
    assert replacement["initial_campaign"]["memories"] == []
    assert not any(replacement["initial_campaign"]["bond"].values())


def test_late_grade_cannot_rewind_or_revive_progress(studio):
    ws, client = studio
    card = cards.read(ws.cfg, "Elena")
    uid = grade(client)
    report = client.get(f"{RUNS}/{uid}").json()
    marker = grader_history.campaign_marker(ws, ws.cfg, "Elena")
    previous = marker.read_bytes()
    report.update(id="earlier", started="2000-01-01T00:00:00+00:00")
    grader_history.record(ws, ws.cfg, report, card)
    assert marker.read_bytes() == previous

    assert client.delete("/api/characters/Elena").is_success
    cards.save(ws.cfg, "Elena", card, create=True)
    replacement = marker.read_bytes()
    report.update(id="late", started="2099-01-01T00:00:00+00:00")
    grader_history.record(ws, ws.cfg, report, card)
    assert marker.read_bytes() == replacement


def test_progress_write_failure_rolls_back_new_grade(studio, monkeypatch):
    ws, client = studio
    uid = grade(client)
    marker = grader_history.campaign_marker(ws, ws.cfg, "Elena")
    previous = marker.read_bytes()
    report = client.get(f"{RUNS}/{uid}").json()
    report.update(id="next", started="2099-01-01T00:00:00+00:00")

    def fail_progress(path, content):
        if path == marker:
            raise OSError("Cannot save progress")
        atomic(path, content)

    monkeypatch.setattr(grader_history, "atomic", fail_progress)
    with pytest.raises(OSError, match="Cannot save progress"):
        grader_history.record(ws, ws.cfg, report, cards.read(ws.cfg, "Elena"))
    assert marker.read_bytes() == previous
    assert not grader_history.report_path(ws, "next").exists()
    assert not grader_history.snapshot_path(ws, "next").exists()


def test_batch_hydration_after_pruning(studio):
    ws, client = studio
    batch = run(client, "drafter/batch", count=1, run_portrait=False)
    item = batch["items"][0]
    url = "/api/drafter/batches/" + batch["batch_id"]

    def hydrated():
        return client.get(url).json()["items"][0]

    newer = grade(client, item["name"])
    assert hydrated()["latest_run_id"] == newer
    assert client.post(
        RUNS + "/cleanup", json={"mode": "selected", "run_ids": [newer]}
    ).is_success
    assert hydrated()["latest_run_id"] == item["run_id"]
    assert client.delete(RUNS + "/" + item["run_id"]).is_success
    result = hydrated()
    assert result["grade_count"] == 0 and result["latest_run_id"] is None
    assert (
        result["latest_overall"] == item["overall"]
        and result["latest_scores"] == item["scores"]
    )


def test_normalize_classification_deduplicates_and_clamps():
    from app import bond_engine

    profile = dict(
        preferences=[{"id": "pref_tea", "label": "Tea"}],
        limits=[{"id": "lim_public", "label": "Public"}],
    )
    raw = {
        "tags": [
            "teamwork",
            "teamwork",
            "made_up_tag",
            "active_listening",
            "thoughtful_question",
            "spontaneous_idea",
            "remembered_detail",
        ],
        "hit_preference_ids": ["pref_tea", "pref_tea", "unknown_pref"],
        "hit_limit_ids": ["lim_public", "bad_limit", "lim_public"],
        "effort": 112.6,
        "personalization": -5.2,
        "dynamic_shift": {"assertiveness": 3.4, "playfulness": -150, "tempo": "2"},
        "memory_worthy": False,
        "memory_summary": "Should be cleared",
    }
    normalized = llm._normalize_classification(raw, profile)
    validated = bond_engine.Classification.model_validate(normalized).model_dump()
    assert validated["tags"] == [
        "teamwork",
        "active_listening",
        "thoughtful_question",
        "spontaneous_idea",
    ]
    assert validated["hit_preference_ids"] == ["pref_tea"]
    assert validated["hit_limit_ids"] == ["lim_public"]
    assert (validated["effort"], validated["personalization"]) == (100, 0)
    assert validated["dynamic_shift"] == dict(
        assertiveness=3, playfulness=-100, tempo=2
    )
    assert validated["memory_summary"] == ""


def test_batch_grade_isolates_character_errors_and_lists_jobs(studio, monkeypatch):
    import time

    ws, client = studio
    real_grade = llm.grade

    async def fail_first(ws_arg, cfg, key, scenario, job):
        if key == "Elena":
            raise ValueError("Simulated classifier failure")
        return await real_grade(ws_arg, cfg, key, scenario, job)

    monkeypatch.setattr(llm, "grade", fail_first)
    job_id = client.post(
        "/api/grader/run",
        json=dict(
            characters=["Elena", "Julian"],
            persona="Witty",
            turns=2,
            relationship="fresh",
        ),
    ).json()["job_id"]
    for _ in range(100):
        state = client.get(f"/api/jobs/{job_id}").json()
        if state["status"] in ("completed", "failed"):
            break
        time.sleep(0.02)
    assert state["status"] == "completed"
    assert len(state["result"]) == 1
    assert state["completed_ids"] == state["result"]
    assert state["errors"] == [
        {"character": "Elena", "error": "Simulated classifier failure"}
    ]
    assert state["current"] == state["total"]
    listed = client.get("/api/jobs", params={"resource": "grader"}).json()
    assert listed and listed[0]["job_id"] == job_id
    runs = client.get(RUNS).json()
    assert len(runs) == 1 and runs[0]["character"] == "Julian"

    # When every character in the batch fails, the job itself fails cleanly.
    job_id_fail = client.post(
        "/api/grader/run",
        json=dict(
            characters=["Elena"],
            persona="Witty",
            turns=2,
            relationship="fresh",
        ),
    ).json()["job_id"]
    for _ in range(100):
        failed = client.get(f"/api/jobs/{job_id_fail}").json()
        if failed["status"] in ("completed", "failed"):
            break
        time.sleep(0.02)
    assert failed["status"] == "failed"
    assert "Elena: Simulated classifier failure" in failed["error"]
