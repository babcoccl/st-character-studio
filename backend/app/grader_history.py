"""Grader reports and their immutable input cards, scoped to the active roster."""

import json
from collections import defaultdict
from hashlib import sha256
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import cards
from .config import LOCK, atomic


def campaign_marker(ws, cfg, key):
    # Deleting a character starts a new lifetime without erasing old reports.
    return cards.child(
        ws.data / "campaigns" / cards.roster_id(cfg), cards.safe(key) + ".json"
    )


def _progress(ws, cfg, key):
    marker = campaign_marker(ws, cfg, key)
    return json.loads(marker.read_bytes()) if marker.exists() else {"id": ""}


def character_lifetime(ws, cfg, key):
    return _progress(ws, cfg, key)["id"]


def reset_character(ws, key, *, card_path=None):
    marker = campaign_marker(ws, ws.cfg, key)
    previous = marker.read_bytes() if marker.is_file() else None
    atomic(marker, dict(id=uuid4().hex))
    # Orphan cleanup already observed a missing card. For Studio deletion,
    # keep the undo point until the card is gone and roll back a failed unlink.
    if card_path is not None:
        try:
            card_path.unlink(missing_ok=True)
        except OSError:
            if previous is None:
                marker.unlink(missing_ok=True)
            else:
                atomic(marker, previous)
            raise
    if can_undo(ws, key):
        backup_path(ws, key).unlink()


def _save_progress(ws, cfg, report):
    outcome = report.get("relationship")
    if not outcome or report["scenario"].get("replay_of"):
        return
    key = report["character"]
    progress = _progress(ws, cfg, key)
    started = report["started"]
    # A late completion must not undo a newer scene or revive a deleted card.
    if outcome.get("lifetime", "") != progress["id"] or started <= progress.get(
        "started", ""
    ):
        return
    progress.update(started=started, campaign=outcome["campaign"])
    atomic(campaign_marker(ws, cfg, key), progress)


def _relationship_reports(ws, cfg, characters):
    roster = cards.roster_id(cfg)
    reports = defaultdict(dict)
    for path in (ws.data / "grader_runs").glob("*.json"):
        report = json.loads(path.read_bytes())
        if report.get("roster_id") != roster or not report.get("relationship"):
            continue
        character = (report["character"], report["relationship"].get("lifetime", ""))
        if character in characters:
            reports[character][report["id"]] = report
    return reports


def _prior_report(reports, replay=None):
    # Older reports only stored outcomes. Reconstruct the original scene's input.
    if replay:
        replay = reports.get(replay["scenario"].get("replay_of"), replay)
    return max(
        (
            report
            for report in reports.values()
            if not report["scenario"].get("replay_of")
            and (not replay or report["created"] < replay["started"])
        ),
        key=lambda report: report["started"],
        default=None,
    )


def starting_campaign(ws, cfg, key, lifetime, replay):
    if replay and "initial_campaign" in replay:
        return replay["initial_campaign"]
    if not replay:
        progress = _progress(ws, cfg, key)
        if progress["id"] == lifetime and "campaign" in progress:
            return progress["campaign"]
    character = (key, lifetime)
    reports = _relationship_reports(ws, cfg, {character})[character]
    prior = _prior_report(reports, replay)
    return prior["relationship"]["campaign"] if prior else None


def _preserve_legacy_progress(ws, reports):
    latest = _prior_report(reports)
    if latest:
        _save_progress(ws, ws.cfg, latest)
    for item in reports.values():
        if (
            "initial_campaign" in item
            or item["scenario"].get("relationship") != "continue"
        ):
            continue
        prior = _prior_report(reports, item)
        item["initial_campaign"] = prior["relationship"]["campaign"] if prior else None
        atomic(report_path(ws, item["id"]), item)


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


def record(ws, cfg, report, card):
    with LOCK:
        uid = report["id"]
        snapshot = snapshot_path(ws, uid)
        path = report_path(ws, uid)
        atomic(snapshot, card)
        try:
            atomic(path, report)
            _save_progress(ws, cfg, report)
        except Exception:
            path.unlink(missing_ok=True)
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


def _delete_runs(ws, ids):
    # Resolve legacy dependencies once per character before removing any source.
    legacy = set()
    characters = set()
    for uid in ids:
        item = detail(ws, uid)
        characters.add(item["character"])
        if item.get("relationship") and "initial_campaign" not in item:
            legacy.add((item["character"], item["relationship"].get("lifetime", "")))
    # External card deletion bypasses Studio's lifetime reset. Never infer it
    # from an unavailable roster directory.
    if ws.cfg.cards_dir.is_dir():
        for key in characters:
            if not cards.child(ws.cfg.cards_dir, key + ".json").exists():
                reset_character(ws, key)
    if legacy:
        for (key, lifetime), reports in _relationship_reports(
            ws, ws.cfg, legacy
        ).items():
            if lifetime == character_lifetime(ws, ws.cfg, key):
                _preserve_legacy_progress(ws, reports)
    for uid in ids:
        report = report_path(ws, uid)
        snapshot = snapshot_path(ws, uid)
        previous = report.read_bytes()
        report.unlink()
        try:
            snapshot.unlink(missing_ok=True)
        except Exception:
            atomic(report, previous)
            raise


def delete(ws, uid):
    with LOCK:
        _delete_runs(ws, [uid])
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
            _delete_runs(ws, ids)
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
