"""Per-character portrait candidates and face-locked wardrobe previews."""

import json
import random
import shutil
from contextlib import contextmanager
from datetime import datetime, timezone
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from pydantic import BaseModel, Field, NonNegativeInt, model_validator

from . import cards, comfy, datasets, grader_history
from .config import LOCK, atomic


class Faces(BaseModel):
    count: int = Field(3, ge=1, le=6)
    visual_profile: dict | None = None


class Looks(BaseModel):
    count: int | None = Field(None, ge=1, le=6)
    outfit_indices: list[NonNegativeInt] | None = Field(
        None, min_length=1, max_length=6
    )
    outfit_index: NonNegativeInt | None = None
    rerender_all: bool = False

    @model_validator(mode="after")
    def one_mode(self):
        choices = (self.count, self.outfit_indices, self.outfit_index)
        if sum(v is not None for v in choices) + self.rerender_all > 1:
            raise ValueError("Choose a count, outfit indices, or re-render all")
        return self


def folder(ws, cfg, key):
    root = cards.child(ws.data, "casting")
    path = cards.child(root, cards.slug(key))
    # Two rosters (or names like A B and A_B) can share a slug.
    owner = cards.roster_id(cfg) + ":" + key
    alternate = cards.child(root, uuid5(NAMESPACE_URL, owner).hex)
    if alternate.is_dir():
        return alternate
    file = cards.child(path, "manifest.json")
    if file.is_file() and json.loads(file.read_bytes()).get("owner", owner) != owner:
        return alternate
    return path


def manifest(ws, cfg, key):
    path = cards.child(folder(ws, cfg, key), "manifest.json")
    if path.is_file():
        return json.loads(path.read_bytes())
    return dict(
        owner=cards.roster_id(cfg) + ":" + key,
        selected_face_id=None,
        faces=[],
        outfits=[],
    )


def _write(ws, cfg, key, data):
    atomic(cards.child(folder(ws, cfg, key), "manifest.json"), data)


def _entry(items, item_id):
    for item in items:
        if item["id"] == item_id:
            return item
    raise HTTPException(404, "Casting image not found")


def _outfits(card):
    return card["data"]["extensions"]["wardrobe_profile"]["outfits"]


def gallery(ws, key):
    with LOCK:
        cfg = ws.cfg
        available = _outfits(cards.read(cfg, key))
        data = manifest(ws, cfg, key)
        for item in data["faces"] + data["outfits"]:
            item["url"] = (
                f"/api/characters/{quote(key, safe='')}/casting/image/{item['filename']}"
            )
        for item in data["outfits"]:
            idx = item["outfit_index"]
            item["face_changed"] = (
                item["face_id"] != data["selected_face_id"]
                or item.get("avatar_revision", 0) != data.get("avatar_revision", 0)
                and not item["face_id"]
            )
            item["outfit_changed"] = (
                idx >= len(available) or item["outfit"] != available[idx]
            )
            item["stale"] = item["face_changed"] or item["outfit_changed"]
        return dict(**data, available_outfits=available)


def clear(ws, cfg, key):
    path = folder(ws, cfg, key)
    if path.is_dir():
        shutil.rmtree(path)


def _lifetime(ws, cfg, key):
    marker = grader_history.campaign_marker(ws, cfg, key)
    return marker.read_bytes() if marker.exists() else b""


def _store(ws, cfg, key, lifetime, section, seed, raw, *, initial=False, **metadata):
    with LOCK:
        if _lifetime(ws, cfg, key) != lifetime:
            raise HTTPException(409, "Character deleted during render")
        cards.read(cfg, key)
        data = manifest(ws, cfg, key)
        old = None
        if section == "faces":
            number = data.get("next_face", 1)
            data["next_face"] = number + 1
            item_id = f"face_{number:02}"
            filename = item_id + ".png"
            if initial:
                # Batch commit already embedded this portrait into the avatar.
                data["selected_face_id"] = item_id
        else:
            item_id = f"outfit_{metadata['outfit_index']:02}"
            filename = f"{item_id}_{seed}.png"
            old = next((i for i in data[section] if i["id"] == item_id), None)
            if old:
                data[section].remove(old)
        item = dict(
            id=item_id,
            filename=filename,
            seed=seed,
            created=datetime.now(timezone.utc).isoformat(),
            **metadata,
        )
        data[section].append(item)
        if section == "outfits":
            data[section].sort(key=lambda i: i["outfit_index"])
        path = folder(ws, cfg, key)
        image = datasets.picture(path, filename)
        atomic(image, raw)
        try:
            _write(ws, cfg, key, data)
        except Exception:
            image.unlink(missing_ok=True)
            raise
        if old:
            datasets.picture(path, old["filename"]).unlink(missing_ok=True)


def avatar_changed(cfg, previous, updated):
    target = cards.avatar(cfg, updated)
    old_name = cards.visual(previous).get("avatar_file")
    if old_name == target.name:
        return False
    if not isinstance(old_name, str) or old_name.casefold() != target.name.casefold():
        return True
    try:
        return not cards.avatar(cfg, previous).samefile(target)
    except (HTTPException, OSError):
        # Missing or invalid old references must still be replaceable.
        return True


@contextmanager
def avatar_change(ws, cfg, key, face_id=None):
    """Keep casting selection in sync with the avatar write or card save."""
    with LOCK:
        data = manifest(ws, cfg, key)
        if not data["faces"] and not data["outfits"]:
            yield
            return
        previous = data.copy()
        data["selected_face_id"] = face_id
        if face_id is None:
            data["avatar_revision"] = data.get("avatar_revision", 0) + 1
        _write(ws, cfg, key, data)
        try:
            yield
        except Exception:
            _write(ws, cfg, key, previous)
            raise


def set_avatar(ws, cfg, key, raw, face_id=None):
    with avatar_change(ws, cfg, key, face_id):
        cards.sync(cfg, key, raw)


def select_face(ws, cfg, key, face_id):
    with LOCK:
        face = _entry(manifest(ws, cfg, key)["faces"], face_id)
        file = datasets.picture(folder(ws, cfg, key), face["filename"])
        set_avatar(ws, cfg, key, file.read_bytes(), face_id)


def delete_face(ws, key, face_id):
    with LOCK:
        cfg = ws.cfg
        cards.read(cfg, key)
        data = manifest(ws, cfg, key)
        if face_id == data["selected_face_id"]:
            raise HTTPException(409, "Select another avatar first")
        face = _entry(data["faces"], face_id)
        data["faces"].remove(face)
        _write(ws, cfg, key, data)
        datasets.picture(folder(ws, cfg, key), face["filename"]).unlink(missing_ok=True)


async def generate_faces(ws, cfg, key, request, job, *, new_card=None, commit=None):
    with LOCK:
        card = new_card or cards.read(cfg, key)
        lifetime = _lifetime(ws, cfg, key)
        if request.visual_profile:
            cards.overlay(cards.visual(card), request.visual_profile)
            cards.Card.model_validate(card)
    base = random.randrange(2**48)
    for n in range(request.count):
        job["stage"] = f"Casting {n + 1}/{request.count}"
        job["logs"].append(f"{key} · {job['stage']}")
        seed = base + n
        raw = await comfy.render(
            cfg,
            ws.mock,
            key,
            "portrait",
            comfy.portrait_prompt(card),
            seed,
            comfy.Render(),
            None,
            face_hint=cards.visual(card)["core_visual"],
        )
        with LOCK:
            initial = commit is not None and n == 0
            if initial:
                commit(raw)
            _store(ws, cfg, key, lifetime, "faces", seed, raw, initial=initial)
        job["current"] += 1


def indices(ws, cfg, key, request):
    size = len(_outfits(cards.read(cfg, key)))
    if request.rerender_all:
        ids = [
            i["outfit_index"]
            for i in manifest(ws, cfg, key)["outfits"]
            if i["outfit_index"] < size
        ]
    elif request.outfit_index is not None:
        ids = [request.outfit_index]
    else:
        ids = request.outfit_indices or list(range(min(size, request.count or 3)))
    if not ids or len(ids) != len(set(ids)) or max(ids) >= size:
        raise ValueError("Choose distinct outfits from the current wardrobe")
    return ids


async def generate_outfit_previews(ws, cfg, key, ids, job):
    with LOCK:
        card = cards.read(cfg, key)
        lifetime = _lifetime(ws, cfg, key)
        data = manifest(ws, cfg, key)
        face_id = data["selected_face_id"]
        avatar = cards.avatar(cfg, card)
        if face_id:
            face = _entry(data["faces"], face_id)
            avatar = datasets.picture(folder(ws, cfg, key), face["filename"])
        if not avatar.is_file():
            raise ValueError("Select a face or upload an avatar first")
    visual = cards.visual(card)
    for n, index in enumerate(ids, 1):
        job["stage"] = f"Lookbook {n}/{len(ids)}"
        job["logs"].append(f"{key} · {job['stage']}")
        outfit = _outfits(card)[index]
        look = comfy.format_outfit(outfit)
        if not look:
            raise ValueError("Add clothing details to this outfit first")
        width, height = (832, 1216) if index % 2 else (896, 1152)
        seed = random.randrange(2**48)
        raw = await comfy.render(
            cfg,
            ws.mock,
            key,
            "stage1",
            comfy.outfit_lookbook_prompt(card, outfit, index),
            seed,
            # A black frame must not fall back to an unswapped face.
            comfy.Render(fix_black=False),
            avatar,
            face_hint=visual["core_visual"],
            width=width,
            height=height,
        )
        subject = visual.get("trigger_word") or key
        _store(
            ws,
            cfg,
            key,
            lifetime,
            "outfits",
            seed,
            raw,
            outfit_index=index,
            outfit=outfit,
            outfit_label=outfit.get("top") or look,
            vibe=outfit.get("vibe", ""),
            face_id=face_id,
            avatar_revision=data.get("avatar_revision", 0),
            caption=f"Editorial photograph of {subject} wearing {look}.",
        )
        job["current"] += 1


def promote_to_stage1(ws, key, outfit_id):
    with LOCK:
        cfg = ws.cfg
        card = cards.read(cfg, key)
        shot = _entry(manifest(ws, cfg, key)["outfits"], outfit_id)
        source = datasets.picture(folder(ws, cfg, key), shot["filename"])
        path = datasets.folder(cfg, key, "stage1")
        dest = datasets.picture(path, shot["filename"])
        caption = cards.child(path, dest.stem + ".txt")
        if dest.exists() or caption.exists():
            raise HTTPException(409, "Already in Stage-1")
        recipe = cards.child(path.parent, path.name + "_zit.yaml")
        atomic(caption, shot["caption"])
        try:
            atomic(dest, source.read_bytes())
            if not recipe.exists():
                trigger = cards.visual(card)["trigger_word"]
                atomic(recipe, datasets.training(path.name, trigger, False))
        except Exception:
            dest.unlink(missing_ok=True)
            caption.unlink(missing_ok=True)
            raise
        return dict(filename=dest.name)
