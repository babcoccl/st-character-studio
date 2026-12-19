import json
import time

import pytest
from fastapi.testclient import TestClient

from app import llm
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
    _, client = studio

    async def fail(*args):
        raise ValueError("Judge unavailable")

    monkeypatch.setattr(llm, "grade", fail)
    run(client, "drafter/batch", count=1, run_portrait=False)
    item = client.get("/api/drafter/batch/latest").json()["latest"]["items"][0]
    assert item["error"] == "Judge unavailable"
    assert item["exists"] and not item["deleted"] and item["grade_count"] == 0
