"""Apply reviewed fields and keep a single undo point across studio sessions."""

import json

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import cards, draft
from .config import LOCK, atomic


class Edit(BaseModel):
    path: str = Field(
        pattern=r"^data\.(description|post_history_instructions|extensions\.(escalation_profile\.takeover_style|tier_actions\.tier_[1-7]))$"
    )
    before: str | list[str]
    after: str | list[str]


class Selection(BaseModel):
    changes: list[Edit] = Field(min_length=1, max_length=3)


def snapshot(ws, key):
    folder = cards.child(ws.data / "tweak_snapshots", cards.roster_id(ws.cfg))
    return cards.child(folder, cards.safe(key) + ".json")


def _read(path):
    if not path.is_file():
        return {"rounds": 0, "undo": []}
    return json.loads(path.read_bytes())


def status(ws, key):
    with LOCK:
        state = _read(snapshot(ws, key))
        return dict(tweak_rounds=state["rounds"], can_revert=bool(state["undo"]))


def apply(ws, key, selection: Selection | None = None):
    with LOCK:
        card = cards.read(ws.cfg, key)
        path = snapshot(ws, key)
        previous = _read(path)
        changes = selection.model_dump()["changes"] if selection else previous["undo"]
        if not changes:
            raise HTTPException(409, "No tweak to revert")
        if len({edit["path"] for edit in changes}) != len(changes):
            raise ValueError("Select only one edit per field")

        # Snapshot just the touched values so unrelated later edits survive undo.
        undo = []
        for edit in changes:
            value = card
            for field in edit["path"].split("."):
                value = value[field]
            # The proposal builder trims the trailing whitespace of this field.
            before = (
                value.rstrip()
                if selection and field == "post_history_instructions"
                else value
            )
            if before != edit["before"]:
                raise HTTPException(
                    409, f"{field} has changed. Refresh before editing."
                )
            if type(value) is not type(edit["after"]):
                raise ValueError("Invalid tweak value")
            undo.append(dict(path=edit["path"], before=edit["after"], after=value))

        updated = draft.apply_changes(card, changes)
        rounds = previous["rounds"] + (1 if selection else -1)
        atomic(path, dict(rounds=rounds, undo=undo if selection else []))
        try:
            cards.save_and_sync(ws.cfg, key, updated)
        except Exception:
            atomic(path, previous)
            raise
        return status(ws, key)
