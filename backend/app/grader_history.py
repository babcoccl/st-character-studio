"""Grader reports and their immutable input cards, scoped to the active roster."""

import json
from collections import defaultdict
from hashlib import sha256
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import cards
from .config import LOCK, atomic


def campaign_marker(ws, cfg, key):
    # Deleting a character starts a new lifetime without erasing old reports.
    return cards.child(
        ws.data / "campaigns" / cards.roster_id(cfg), cards.safe(key) + ".json"
    )


def character_lifetime(ws, cfg, key):
    marker = campaign_marker(ws, cfg, key)
    return json.loads(marker.read_bytes())["id"] if marker.exists() else ""


def report_path(ws, uid):
    return cards.child(ws.data / "grader_runs", cards.safe(uid) + ".json")


def snapshot_path(ws, uid):
    return cards.child(ws.data / "grader_snapshots", cards.safe(uid) + ".json")


def backup_path(ws, key):
    path = snapshot_path(ws, "pre_restore_" + cards.safe(key))
    roster = cards.roster_id(ws.cfg)
    scoped = cards.child(cards.child(path.parent, roster), path.name)
    # Keep the standard backup location unless another roster owns it.
    if scoped.is_file() or (
        path.is_file() and json.loads(path.read_bytes()).get("roster_id") != roster
    ):
        return scoped
    return path


def record(ws, report, card):
    with LOCK:
        uid = report["id"]
        snapshot = snapshot_path(ws, uid)
        atomic(snapshot, card)
        try:
            atomic(report_path(ws, uid), report)
        except Exception:
            snapshot.unlink(missing_ok=True)
            raise


def detail(ws, uid):
    with LOCK:
        path = report_path(ws, uid)
        if not path.is_file():
            raise HTTPException(404, "Grader report not found")
        report = json.loads(path.read_bytes())
        roster = cards.roster_id(ws.cfg)
        if report.get("roster_id", roster) != roster or report["id"] != uid:
            raise HTTPException(404, "Grader report not found")
        report["has_snapshot"] = snapshot_path(ws, uid).is_file()
        # A surviving re-grade can itself seed a replay after its original is pruned.
        source = report.get("scenario", {}).get("replay_of")
        report["replay_source"] = (
            source if source and report_path(ws, source).is_file() else uid
        )
        return report


def summaries(ws):
    with LOCK:
        rows = []
        roster = cards.roster_id(ws.cfg)
        snapshots = {
            p.stem for p in (ws.data / "grader_snapshots").glob("*.json") if p.is_file()
        }
        live = {p.stem for p in ws.cfg.cards_dir.glob("*.json") if p.is_file()}
        for path in (ws.data / "grader_runs").glob("*.json"):
            item = json.loads(path.read_bytes())
            if item.get("roster_id", roster) != roster:
                continue
            scenario = item.get("scenario", {})
            rows.append(
                dict(
                    id=item["id"],
                    character=item["character"],
                    created=item["created"],
                    started=item.get("started", item["created"]),
                    scores=item["scores"],
                    overall=item["overall"],
                    has_snapshot=item["id"] in snapshots,
                    exists=item["character"] in live,
                    turns_count=len(item.get("turns", [])),
                    persona=scenario.get("persona", ""),
                    relationship_mode=scenario.get("relationship", "off"),
                )
            )
        return sorted(rows, key=lambda r: (r["created"], r["id"]), reverse=True)


def delete(ws, uid):
    with LOCK:
        detail(ws, uid)
        report = report_path(ws, uid)
        snapshot = snapshot_path(ws, uid)
        previous = report.read_bytes()
        report.unlink()
        try:
            snapshot.unlink(missing_ok=True)
        except Exception:
            atomic(report, previous)
            raise
        return dict(deleted=uid)


class Cleanup(BaseModel, extra="forbid"):
    mode: Literal["orphaned", "keep_latest", "selected"]
    keep_per_character: int = Field(default=2, ge=1, le=20, strict=True)
    character: str | None = Field(default=None, min_length=1)
    preserve_best: bool = True
    run_ids: list[str] = Field(default_factory=list)
    dry_run: bool = False
    expected_ids: list[str] | None = None


def _candidates(rows, request):
    if request.mode == "selected":
        selected = set(request.run_ids)
        return [row["id"] for row in rows if row["id"] in selected]
    if request.mode == "orphaned":
        return [row["id"] for row in rows if not row["exists"]]

    groups = defaultdict(list)
    for row in rows:
        if request.character is None or request.character == row["character"]:
            groups[row["character"]].append(row)
    result = []
    for runs in groups.values():
        best = max(runs, key=lambda r: r["overall"]) if request.preserve_best else None
        for run in runs[request.keep_per_character :]:
            if run is not best:
                result.append(run["id"])
    return result


def cleanup(ws, request):
    with LOCK:
        if (
            request.mode == "keep_latest"
            and "keep_per_character" not in request.model_fields_set
        ):
            raise HTTPException(422, "Specify how many recent runs to keep")
        if request.mode == "orphaned" and not ws.cfg.cards_dir.is_dir():
            raise HTTPException(409, "Cards folder unavailable")
        rows = summaries(ws)
        ids = _candidates(rows, request)
        if not request.dry_run:
            if request.expected_ids is not None and set(ids) != set(
                request.expected_ids
            ):
                raise HTTPException(409, "History changed. Preview cleanup again.")
            for uid in ids:
                delete(ws, uid)
        return dict(
            deleted_count=len(ids), deleted_ids=ids, kept_count=len(rows) - len(ids)
        )


def _snapshot(ws, report):
    if not report["has_snapshot"]:
        raise HTTPException(404, "Snapshot not captured for legacy run")
    card = json.loads(snapshot_path(ws, report["id"]).read_bytes())
    if card["data"]["name"] != report["character"]:
        raise HTTPException(409, "Snapshot does not match this character")
    return card


def _changes(before, after, parent=""):
    # Group whole profiles and lists, but distinguish takeover style from other pacing edits.
    changes = []
    for key in sorted(before.keys() | after.keys()):
        path = f"{parent}.{key}" if parent else key
        old, new = before.get(key), after.get(key)
        if key in before and key in after and old == new:
            continue
        if path in {
            "data",
            "data.extensions",
            "data.extensions.escalation_profile",
            "data.character_book",
        }:
            changes.extend(_changes(old or {}, new or {}, path))
            continue
        label = {"first_mes": "First message", "entries": "Lorebook entries"}.get(
            key, key.replace("_", " ").capitalize()
        )
        changes.append(dict(path=path, label=label, before=old, after=new))
    return changes


def _revision(card):
    return sha256(json.dumps(card, sort_keys=True).encode()).hexdigest()


def _restore_pair(ws, uid):
    report = detail(ws, uid)
    after = _snapshot(ws, report)
    key = report["character"]
    before = cards.canonical(cards.read(ws.cfg, key))
    lifetime = report.get(
        "lifetime", report.get("relationship", {}).get("lifetime", "")
    )
    if lifetime != character_lifetime(ws, ws.cfg, key):
        raise HTTPException(
            409, "This run belongs to a deleted character with the same name"
        )
    cards.visual(after)["avatar_file"] = cards.visual(before)["avatar_file"]
    return before, after


def diff(ws, uid, against=None):
    with LOCK:
        if against:
            # The comparison panel reads left to right, primary (A) then baseline (B).
            before = _snapshot(ws, detail(ws, uid))
            after = _snapshot(ws, detail(ws, against))
        else:
            before, after = _restore_pair(ws, uid)
        changes = _changes(before, after)
        return dict(changes=changes, identical=not changes, revision=_revision(before))


def _save_restored(cfg, key, card):
    # A card can be graded before its first portrait is generated.
    save = cards.save_and_sync if cards.avatar(cfg, card).exists() else cards.save
    save(cfg, key, card, replace=True)


def restore(ws, uid, revision=None):
    with LOCK:
        before, after = _restore_pair(ws, uid)
        key = before["data"]["name"]
        if revision and revision != _revision(before):
            raise HTTPException(409, "Card changed. Preview the differences again.")
        changes = _changes(before, after)
        path = backup_path(ws, key)
        if not changes:
            return dict(
                restored=key,
                from_run_id=uid,
                can_undo_restore=can_undo(ws, key),
                changed_count=0,
            )
        previous = path.read_bytes() if path.is_file() else None
        atomic(
            path,
            dict(
                roster_id=cards.roster_id(ws.cfg),
                card=before,
                restored=_revision(after),
            ),
        )
        try:
            _save_restored(ws.cfg, key, after)
        except Exception:
            if previous is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, previous)
            raise
        return dict(
            restored=key,
            from_run_id=uid,
            can_undo_restore=True,
            changed_count=len(changes),
        )


def can_undo(ws, key):
    with LOCK:
        path = backup_path(ws, key)
        return path.is_file() and json.loads(path.read_bytes()).get(
            "roster_id"
        ) == cards.roster_id(ws.cfg)


def undo(ws, key):
    with LOCK:
        current = cards.canonical(cards.read(ws.cfg, key))
        if not can_undo(ws, key):
            raise HTTPException(404, "No restore to undo")
        path = backup_path(ws, key)
        backup = json.loads(path.read_bytes())
        if _revision(current) != backup["restored"]:
            raise HTTPException(
                409, "Card has changed since restore. Undo would overwrite later edits."
            )
        card = backup["card"]
        cards.visual(card)["avatar_file"] = cards.visual(current)["avatar_file"]
        _save_restored(ws.cfg, key, card)
        path.unlink()
        return dict(restored=key, can_undo_restore=False)
