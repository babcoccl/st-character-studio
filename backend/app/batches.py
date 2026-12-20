"""Persist original batch results and join them to the current roster on read."""

import json
from collections import defaultdict

from fastapi import HTTPException

from . import cards, casting, llm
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
    batch = _read(ws.data / "batch_latest.json")
    if batch and batch.get("roster_id") == cards.roster_id(ws.cfg):
        return batch
    return max(_archives(ws), key=lambda b: b.get("started", ""), default=None)


def load(ws, batch_id):
    batch = _archive(ws, _path(ws, batch_id), cards.roster_id(ws.cfg))
    if not batch:
        raise HTTPException(404, "Batch not found")
    return batch


def archive_latest(ws):
    # Preserve the old snapshot before another launch replaces it. Settings may
    # point to a different Cards folder until the user switches back.
    batch = _read(ws.data / "batch_latest.json")
    if batch:
        path = _path(ws, batch["batch_id"])
        if not path.exists():
            atomic(path, batch)


def _archive(ws, path, roster_id):
    with LOCK:
        batch = _read(path)
        if not batch:
            return None
        if "roster_id" in batch:
            return batch if batch["roster_id"] == roster_id else None

        snapshot = _read(ws.data / "batch_latest.json")
        current = snapshot is not None and snapshot["batch_id"] == batch["batch_id"]
        if current and "roster_id" in snapshot:
            batch["roster_id"] = snapshot["roster_id"]
        else:
            # Legacy runs only recorded filenames. Leave an unmatched run
            # unclaimed so it can be recovered after a Cards folder change.
            if cards.roster_id(ws.cfg) != roster_id or not any(
                _exists(ws, item) for item in batch["items"]
            ):
                return None
            batch["roster_id"] = roster_id
        _write(ws, batch, current)
        return batch if batch["roster_id"] == roster_id else None


def _archives(ws):
    roster_id = cards.roster_id(ws.cfg)
    for path in (ws.data / "batch_runs").glob("*.json"):
        if not path.is_symlink():
            batch = _archive(ws, path, roster_id)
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


def member(ws, batch_id, name):
    batch = load(ws, batch_id)
    for item in batch["items"]:
        if item["name"] == name and _exists(ws, item):
            return batch, item
    raise HTTPException(404, "Character unavailable in this batch")


def set_kept(ws, batch_id, name, kept):
    with LOCK:
        batch, item = member(ws, batch_id, name)
        item["kept"] = kept
        _write(ws, batch, (latest(ws) or {}).get("batch_id") == batch_id)


def mark_deleted(ws, key):
    # Keep a tombstone even if a future draft reuses the filename.
    with LOCK:
        latest_id = (latest(ws) or {}).get("batch_id")
        for batch in _archives(ws):
            for item in batch["items"]:
                if item["name"] == key and _saved(item) and not item.get("deleted"):
                    item.update(deleted=True, kept=False)
                    _write(ws, batch, latest_id == batch["batch_id"])
                    break


def _saved(item):
    return item.get("saved", item["status"] == "completed")


def _exists(ws, item):
    if item.get("deleted") or not _saved(item):
        return False
    return cards.child(ws.cfg.cards_dir, cards.safe(item["name"]) + ".json").is_file()


def _grades(ws, archives):
    # A playtest that started before this card was saved belongs to a namesake,
    # even if its report finished after the replacement was created.
    since = defaultdict(str)
    for batch in archives:
        for item in batch["items"]:
            if _saved(item) and not item.get("deleted"):
                saved_at = item.get("saved_at") or batch.get("started", "")
                name = item["name"]
                since[name] = max(since[name], saved_at)
    grades = defaultdict(list)
    for run in llm.runs(ws):  # newest first
        if run["started"] >= since[run["character"]]:
            grades[run["character"]].append(run)
    return grades


def roster_scores(ws):
    grades = _grades(ws, _archives(ws))
    return {name: runs[0]["overall"] for name, runs in grades.items()}


def hydrate(ws, batch, grades=None):
    if grades is None:
        grades = _grades(ws, [batch])
    for item in batch["items"]:
        exists = _exists(ws, item)
        runs = grades[item["name"]] if exists else []
        newest = runs[0] if runs else {}
        assets = casting.manifest(ws, ws.cfg, item["name"]) if exists else {}
        item.update(
            exists=exists,
            deleted=bool(item.get("deleted") or (_saved(item) and not exists)),
            kept=exists and bool(item.get("kept")),
            initial_overall=item.get("overall"),
            initial_run_id=item.get("run_id"),
            latest_overall=newest.get("overall", item.get("overall") if exists else None),
            latest_scores=newest.get("scores", item.get("scores") if exists else None),
            latest_run_id=newest.get("id"),
            grade_count=len(runs),
            face_count=len(assets.get("faces", [])),
            outfit_preview_count=len(assets.get("outfits", [])),
        )
    return batch


def summaries(ws):
    archives = list(_archives(ws))
    grades = _grades(ws, archives)
    result = []
    for batch in archives:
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
