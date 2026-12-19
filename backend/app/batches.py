"""Persist original batch results and join them to the current roster on read."""

import json
from collections import defaultdict

from fastapi import HTTPException

from . import cards, llm
from .config import LOCK, atomic


def _path(ws, batch_id):
    return cards.child(ws.data / "batch_runs", cards.safe(batch_id) + ".json")


def _read(path):
    if not path.is_file():
        return None
    try:
        batch = json.loads(path.read_bytes())
    except json.JSONDecodeError:
        return None
    if not isinstance(batch, dict) or not isinstance(batch.get("items"), list):
        return None
    batch.setdefault("batch_id", batch.get("job_id", "legacy"))
    return batch


def latest(ws):
    return _read(ws.data / "batch_latest.json")


def load(ws, batch_id):
    batch = _read(_path(ws, batch_id))
    if not batch:
        raise HTTPException(404, "Batch not found")
    return batch


def archive_latest(ws):
    # A pre-workbench installation has a single snapshot. Copy it before the next run.
    batch = latest(ws)
    if batch:
        path = _path(ws, batch["batch_id"])
        if not path.exists():
            atomic(path, batch)


def _archives(ws):
    for path in (ws.data / "batch_runs").glob("*.json"):
        if not path.is_symlink():
            batch = _read(path)
            if batch:
                yield batch


def _write(ws, batch, is_latest):
    atomic(_path(ws, batch["batch_id"]), batch)
    if is_latest:
        atomic(ws.data / "batch_latest.json", batch)


def persist(ws, batch):
    with LOCK:
        # Keep decisions made while the next character was generating.
        previous = _read(_path(ws, batch["batch_id"]))
        if previous:
            for old, item in zip(previous["items"], batch["items"]):
                for flag in ("kept", "deleted"):
                    if flag in old:
                        item[flag] = old[flag]
        _write(ws, batch, True)


def set_kept(ws, batch_id, name, kept):
    with LOCK:
        batch = load(ws, batch_id)
        item = next((i for i in batch["items"] if i["name"] == name), None)
        if not item or item.get("deleted") or not _exists(ws, item):
            raise HTTPException(404, "Character unavailable in this batch")
        item["kept"] = kept
        _write(ws, batch, (latest(ws) or {}).get("batch_id") == batch_id)


def mark_deleted(ws, key):
    # Keep a tombstone even if a future draft reuses the filename.
    with LOCK:
        latest_id = (latest(ws) or {}).get("batch_id")
        for batch in _archives(ws):
            for item in batch["items"]:
                if item["name"] == key and not item.get("deleted"):
                    item.update(deleted=True, kept=False)
                    _write(ws, batch, latest_id == batch["batch_id"])
                    break


def _exists(ws, item):
    if not item.get("saved", item["status"] == "completed"):
        return False
    return cards.child(ws.cfg.cards_dir, cards.safe(item["name"]) + ".json").is_file()


def _grades(ws):
    grades = defaultdict(list)
    for run in llm.runs(ws):  # newest first
        grades[run["character"]].append(run)
    return grades


def hydrate(ws, batch, grades=None):
    if grades is None:
        grades = _grades(ws)
    for item in batch["items"]:
        exists = not item.get("deleted") and _exists(ws, item)
        deleted = bool(
            item.get("deleted") or (item["status"] == "completed" and not exists)
        )
        runs = grades[item["name"]] if exists else []
        newest = runs[0] if runs else {}
        item.update(
            exists=exists,
            deleted=deleted,
            kept=exists and bool(item.get("kept")),
            initial_overall=item.get("overall"),
            initial_run_id=item.get("run_id"),
            latest_overall=newest.get("overall"),
            latest_scores=newest.get("scores"),
            latest_run_id=newest.get("id"),
            grade_count=len(runs),
        )
    return batch


def summaries(ws):
    grades = _grades(ws)
    result = []
    for batch in _archives(ws):
        items = hydrate(ws, batch, grades)["items"]
        scores = [i["latest_overall"] for i in items if i["latest_overall"] is not None]
        result.append(
            dict(
                batch_id=batch["batch_id"],
                started=batch.get("started", ""),
                status=batch["status"],
                requested=batch["requested"],
                saved_count=sum(i["exists"] for i in items),
                kept_count=sum(i["kept"] for i in items),
                avg_score=round(sum(scores) / len(scores), 2) if scores else None,
            )
        )
    return sorted(result, key=lambda b: b["started"], reverse=True)
