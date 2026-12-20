"""Read-only catalog with lightweight, one-based collection summaries."""

import json
import random
import re
from copy import deepcopy
from functools import lru_cache
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, NonNegativeInt

from . import cards
from .config import LOCK


class Selection(BaseModel):
    collection_id: int
    mode: Literal["replace", "append"]
    outfit_indices: list[NonNegativeInt] | None = None
    lingerie_indices: list[NonNegativeInt] | None = None
    sample_outfits: int | None = Field(None, ge=0, le=25)
    sample_lingerie: int | None = Field(None, ge=0, le=25)


def _metadata(path):
    rows = {}
    category = "Uncategorized"
    if not path.is_file():
        return rows
    for line in path.read_text("utf-8-sig").splitlines():
        line = line.strip()
        if line.startswith("## "):
            category = line[3:].strip() or "Uncategorized"
            continue
        cells = [
            c.strip().replace(r"\|", "|")
            for c in re.split(r"(?<!\\)\|", line.strip("|"))
        ]
        if len(cells) >= 2 and cells[0].isdecimal() and cells[1]:
            number, name, palette, signature = (cells + ["", ""])[:4]
            rows[int(number)] = dict(
                name=name, category=category, palette=palette, signature_look=signature
            )
    return rows


@lru_cache(maxsize=4)
def _parse(path, modified, index_modified):
    rows = _metadata(path.with_name("wardrobe_index.md"))
    source = json.loads(path.read_text("utf-8-sig"))
    if not isinstance(source, list):
        raise ValueError("Expected an array of wardrobe collections")
    summaries, profiles = [], []
    for i, entry in enumerate(source, 1):
        if not isinstance(entry, dict) or "wardrobe_profile" not in entry:
            raise ValueError(f"Missing wardrobe profile in collection {i}")
        profile = cards.Wardrobe.model_validate(entry["wardrobe_profile"])
        profiles.append(dict(outfits=profile.outfits, lingerie=profile.lingerie))
        meta = rows.get(
            i,
            dict(
                name=f"Collection #{i:03}",
                category="Uncategorized",
                palette="",
                signature_look="",
            ),
        )
        summaries.append(
            dict(
                id=i,
                number=f"{i:03}",
                **meta,
                outfit_count=len(profile.outfits),
                lingerie_count=len(profile.lingerie),
            )
        )
    return summaries, profiles


def _catalog(cfg):
    path = cfg.wardrobe_catalog_path
    if not path.is_file():
        raise HTTPException(
            404, "Wardrobe catalog missing. Check the path in Settings."
        )
    index = path.with_name("wardrobe_index.md")
    return _parse(
        path,
        path.stat().st_mtime_ns,
        index.stat().st_mtime_ns if index.is_file() else None,
    )


def list_collections(cfg, *, category="", query=""):
    summaries, _ = _catalog(cfg)
    term = query.strip().casefold()
    matches = [
        row
        for row in summaries
        if (not category or category == row["category"])
        and any(
            term in row[k].casefold()
            for k in ("name", "palette", "signature_look", "number")
        )
    ]
    return dict(
        categories=list(dict.fromkeys(r["category"] for r in summaries)),
        total=len(matches),
        collections=matches,
    )


def get_collection(cfg, collection_id: int):
    summaries, profiles = _catalog(cfg)
    if not 1 <= collection_id <= len(summaries):
        raise HTTPException(404, "Unknown wardrobe collection")
    return {**summaries[collection_id - 1], **profiles[collection_id - 1]}


def matching_ids(cfg, collection_ids=None, categories=None):
    rows, _ = _catalog(cfg)
    ids = [
        r["id"]
        for r in rows
        if (not collection_ids or r["id"] in collection_ids)
        and (not categories or r["category"] in categories)
    ]
    if not ids:
        raise ValueError("No collections match these wardrobe filters")
    return ids


def _pick(items, indices=None, count=None, rng=random):
    if indices is not None:
        if (
            count is not None
            or len(set(indices)) != len(indices)
            or any(i >= len(items) for i in indices)
        ):
            raise ValueError("Choose valid, unique item indices or a sample size")
        return [items[i] for i in indices]
    return rng.sample(items, min(count, len(items))) if count else list(items)


def sample_wardrobe(
    cfg,
    *,
    collection_ids=None,
    categories=None,
    outfit_count=5,
    lingerie_count=5,
    rng=None,
):
    rng = rng or random
    row = get_collection(cfg, rng.choice(matching_ids(cfg, collection_ids, categories)))
    profile = dict(
        outfits=_pick(row["outfits"], count=outfit_count, rng=rng),
        lingerie=_pick(row["lingerie"], count=lingerie_count, rng=rng),
    )
    return dict(
        collection_id=row["id"],
        collection_name=row["name"],
        category=row["category"],
        wardrobe_profile=deepcopy(profile),
    )


def apply_catalog(cfg, key, selection):
    row = get_collection(cfg, selection.collection_id)
    checked = (
        selection.outfit_indices is not None or selection.lingerie_indices is not None
    )

    def select(items, indices, count):
        if checked and indices is None and count is None:
            return []
        return _pick(items, indices, count)

    chosen = dict(
        outfits=select(
            row["outfits"], selection.outfit_indices, selection.sample_outfits
        ),
        lingerie=select(
            row["lingerie"], selection.lingerie_indices, selection.sample_lingerie
        ),
    )
    if not any(chosen.values()):
        raise ValueError("Choose at least one item")
    with LOCK:
        card = cards.read(cfg, key)
        profile = card["data"]["extensions"]["wardrobe_profile"]
        for field, values in chosen.items():
            profile[field] = (
                profile.get(field, []) if selection.mode == "append" else []
            ) + values
        if not cards.avatar(cfg, card).exists():
            return cards.save(cfg, key, card)
        return cards.save_and_sync(cfg, key, card)
