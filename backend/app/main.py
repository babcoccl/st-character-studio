import asyncio
import random
from typing import Literal
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException, Response, UploadFile, Body
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import (
    batches,
    campaigns,
    cards,
    casting,
    comfy,
    datasets,
    draft,
    grader_history,
    llm,
    concepts,
    tweaks,
    wardrobe,
)
from .config import LOCK, ROOT, Workspace, Settings, atomic, DEFAULTS
from .services.llm_provider import smoke_test

Stage = Literal["portrait", "stage1", "stage2"]


class PortraitPreview(BaseModel):
    visual_profile: dict | None = None
    wardrobe_profile: cards.Wardrobe | None = None
    seed: int | None = Field(None, ge=0, le=2**53 - 1)


def create_app(workspace=None):
    ws = workspace or Workspace()
    if ws.mock:
        datasets.seed_mock(ws)
    batches.archive_latest(ws)
    app = FastAPI(title="Character Studio")
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost", "testserver", DEFAULTS["STUDIO_HOST"]],
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["GET", "PUT", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )
    jobs = {}
    tasks = set()

    @app.middleware("http")
    async def local(request, call_next):
        origin = request.headers.get("origin")
        if origin and origin not in {
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            str(request.base_url).rstrip("/"),
        }:
            return Response(status_code=403)
        return await call_next(request)

    async def invalid(request, exc):
        return JSONResponse(status_code=422, content={"detail": str(exc)[:500]})

    for error in [OSError, ValueError, KeyError, IndexError, httpx.HTTPError]:
        app.add_exception_handler(error, invalid)

    def start(resource, total, work):
        if any(
            j["resource"] == resource and j["status"] in ("pending", "running")
            for j in jobs.values()
        ):
            raise HTTPException(409, "Already running")
        uid = uuid4().hex
        job = jobs[uid] = dict(
            job_id=uid,
            resource=resource,
            status="pending",
            current=0,
            total=total,
            logs=[],
        )

        async def run():
            job["status"] = "running"
            try:
                job["result"] = await work(job)
                job["status"] = "completed"
            except Exception as e:
                job.update(status="failed", error=str(e)[:600] or type(e).__name__)

        task = asyncio.create_task(run())
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        return dict(job_id=uid)

    @app.get("/api/jobs")
    def list_jobs(resource: str | None = None):
        items = [
            j
            for j in reversed(list(jobs.values()))
            if not resource or j["resource"] == resource
        ]
        return items[:20]

    @app.get("/api/jobs/{uid}")
    def job(uid: str):
        if uid not in jobs:
            raise HTTPException(404, "Unknown job")
        return jobs[uid]

    @app.post("/api/jobs/{uid}/cancel")
    def cancel_job(uid: str):
        if uid not in jobs:
            raise HTTPException(404, "Unknown job")
        jobs[uid]["cancel"] = True
        return dict(job_id=uid, cancel=True)

    @app.get("/api/system/config")
    def config():
        return ws.public()

    @app.put("/api/system/config")
    def configure(cfg: Settings):
        return ws.update(cfg)

    @app.get("/api/system/health")
    async def health():
        cfg = ws.cfg
        status, *providers = await asyncio.gather(
            comfy.status(cfg, ws.mock),
            *[llm.reachable(p, ws.mock) for p in cfg.llm_providers],
        )
        paths = {
            k: getattr(cfg, k).exists()
            for k in Settings.model_fields
            if k.endswith(("_dir", "_path"))
        }
        paths["wardrobe_catalog_path"] = cfg.wardrobe_catalog_path.is_file()
        return dict(mock=ws.mock, comfy=status, providers=providers, paths=paths)

    @app.get("/api/wardrobe-catalog")
    def collections(category: str = "", q: str = ""):
        return wardrobe.list_collections(ws.cfg, category=category, query=q)

    @app.get("/api/wardrobe-catalog/{collection_id}")
    def collection(collection_id: int):
        return wardrobe.get_collection(ws.cfg, collection_id)

    @app.post("/api/characters/{key}/wardrobe/apply-catalog")
    def assign_wardrobe(key: str, selection: wardrobe.Selection):
        return wardrobe.apply_catalog(ws.cfg, key, selection)

    @app.get("/api/characters")
    async def roster():
        cfg = ws.cfg
        available = (await comfy.status(cfg, ws.mock))["loras"]
        scores = batches.roster_scores(ws)
        result = []
        roster_cards = list(cards.roster(cfg))
        known = {key: cards.traits(card) for key, card in roster_cards}
        for key, card in roster_cards:
            name = cards.slug(key)
            names = [n.replace("\\", "/").split("/")[-1] for n in available]
            version = (
                2
                if name + "_v2_zit.safetensors" in names
                else 1
                if name + "_zit.safetensors" in names
                or cards.visual(card).get("lora_name") in names
                else 0
            )
            result.append(
                dict(
                    name=key,
                    avatar=f"/api/characters/{key}/avatar"
                    if cards.avatar(cfg, card).is_file()
                    else None,
                    tags=card["data"]["tags"],
                    archetype=card["data"]["extensions"]["escalation_profile"].get(
                        "archetype", ""
                    ),
                    lora=version,
                    score=scores.get(key),
                    lint=len(cards.lint(cfg, card, known)),
                    can_undo_restore=grader_history.can_undo(ws, key),
                    **tweaks.status(ws, key),
                )
            )
        return result

    @app.get("/api/campaigns")
    def campaign_list():
        return campaigns.list_campaigns(ws.cfg)

    @app.post("/api/campaigns")
    def campaign_create(body: dict = Body(default={})):
        return campaigns.create_campaign(ws.cfg, body)

    @app.post("/api/campaigns/draft/outline")
    async def campaign_outline(request: campaigns.Brief):
        return await campaigns.draft_outline(ws, request)

    @app.get("/api/campaigns/{slug}")
    def campaign_read(slug: str):
        return campaigns.read_campaign(ws.cfg, slug)

    @app.put("/api/campaigns/{slug}")
    def campaign_save(slug: str, body: dict):
        return campaigns.save_campaign(ws.cfg, slug, body)

    @app.delete("/api/campaigns/{slug}")
    def campaign_delete(slug: str, remove_exports: bool = False):
        cfg = ws.cfg
        campaigns.delete_campaign(
            cfg, slug, remove_exports, cover=campaigns.cover_path(ws, cfg, slug)
        )
        return {"deleted": slug}

    @app.post("/api/campaigns/{slug}/cast/integrate")
    async def campaign_cast(slug: str, provider_id: str | None = None):
        return await campaigns.cast_pass(ws, slug, provider_id=provider_id)

    @app.post("/api/campaigns/{slug}/refine")
    async def campaign_refine(slug: str):
        return await campaigns.cast_pass(ws, slug, refine=True)

    @app.post("/api/campaigns/{slug}/cover")
    async def campaign_cover(slug: str):
        return await campaigns.render_cover(ws, slug)

    @app.get("/api/campaigns/{slug}/cover")
    def campaign_poster(slug: str):
        path = campaigns.cover_path(ws, ws.cfg, slug)
        if not path.is_file():
            raise HTTPException(404, "No campaign cover")
        return Response(path.read_bytes(), media_type="image/png")

    @app.post("/api/campaigns/{slug}/compile")
    def campaign_compile(slug: str):
        return campaigns.compile_campaign(ws, ws.cfg, slug)

    @app.post("/api/characters")
    def create(name: str, duplicate: str = ""):
        cfg = ws.cfg
        card = cards.blank(name)
        if duplicate:
            source = cards.read(cfg, duplicate)
            old = cards.avatar(cfg, source)
            source["data"]["name"] = name
            for k in ("full_name", "avatar_file", "lora_name", "trigger_word"):
                cards.visual(source)[k] = cards.visual(card)[k]
            card = source
        saved = cards.save(cfg, name, card, True)
        if duplicate and old.is_file() and not cards.avatar(cfg, card).exists():
            cards.sync(cfg, name, old.read_bytes())
        return saved

    @app.post("/api/characters/sync-all")
    def all_png():
        errors = {}
        for key, _ in cards.roster(ws.cfg):
            try:
                cards.sync(ws.cfg, key)
            except (HTTPException, OSError, ValueError) as exc:
                errors[key] = str(exc)
        return errors

    @app.get("/api/characters/{key}")
    def character(key: str):
        return cards.read(ws.cfg, key)

    @app.put("/api/characters/{key}")
    def put(key: str, card: cards.Card, sync_png: bool = False):
        save = cards.save_and_sync if sync_png else cards.save
        updated = card.model_dump(exclude_unset=True)
        with LOCK:
            cfg = ws.cfg
            if casting.avatar_changed(cfg, cards.read(cfg, key), updated):
                with casting.avatar_change(ws, cfg, key):
                    return save(cfg, key, updated)
            return save(cfg, key, updated)

    @app.post("/api/characters/{key}/apply-tweak")
    def apply_tweak(key: str, selection: tweaks.Selection):
        return tweaks.apply(ws, key, selection)

    @app.post("/api/characters/{key}/revert-tweak")
    def revert_tweak(key: str):
        return tweaks.apply(ws, key)

    @app.post("/api/characters/{key}/undo-restore")
    def undo_restore(key: str):
        return grader_history.undo(ws, key)

    @app.delete("/api/characters/{key}")
    def delete_character(key: str, batch_id: str | None = None):
        with LOCK:
            cfg = ws.cfg
            if batch_id is not None:
                batches.member(ws, batch_id, key)
            saved = cards.read(cfg, key)
            avatar_path = cards.avatar(cfg, saved)
            json_path = cards.child(cfg.cards_dir, key + ".json")
            grader_history.reset_character(ws, key, card_path=json_path)
            avatar_path.unlink(missing_ok=True)
            tweaks.snapshot(ws, key).unlink(missing_ok=True)
            preview_path(key).unlink(missing_ok=True)
            casting.clear(ws, cfg, key)
            batches.mark_deleted(ws, key)
        return dict(deleted=key)

    @app.post("/api/characters/{key}/sync-png")
    def sync(key: str):
        cards.sync(ws.cfg, key)

    @app.get("/api/characters/{key}/avatar")
    def avatar(key: str, thumb: bool = False):
        return Response(
            datasets.image_bytes(cards.avatar(ws.cfg, character(key)), thumb),
            media_type="image/png",
        )

    @app.post("/api/characters/{key}/avatar")
    async def upload(key: str, file: UploadFile | None = None):
        raw = (
            await file.read()
            if file
            else cards.child(
                ws.data / "portraits", cards.safe(key) + ".png"
            ).read_bytes()
        )
        casting.set_avatar(ws, ws.cfg, key, raw)

    async def render_portrait(card, seed):
        return await comfy.render(
            ws.cfg,
            ws.mock,
            card["data"]["name"],
            "portrait",
            comfy.portrait_prompt(card),
            seed,
            comfy.Render(),
            None,
            face_hint=cards.visual(card).get("core_visual", ""),
        )

    def preview_path(key):
        # Dataset renders occupy the top level, including names ending in _preview.
        folder = cards.child(ws.data / "portraits", cards.roster_id(ws.cfg))
        return cards.child(folder, cards.safe(key) + "_preview.png")

    def checked_preview(key, version):
        path = preview_path(key)
        if not path.is_file():
            raise HTTPException(404, "Generate a portrait preview first")
        if version is not None and version != str(path.stat().st_mtime_ns):
            raise HTTPException(
                409, "Another preview replaced this one. Generate again."
            )
        return path

    @app.post("/api/characters/{key}/portrait/preview")
    async def preview_portrait(key: str, request: PortraitPreview = PortraitPreview()):
        with LOCK:
            path = preview_path(key)
            card = cards.read(ws.cfg, key)
        overrides = request.model_dump(
            exclude_none=True, exclude_unset=True, exclude={"seed"}
        )
        cards.overlay(card["data"]["extensions"], overrides)
        cards.Card.model_validate(card)
        seed = request.seed if request.seed is not None else random.randrange(2**48)
        raw = await render_portrait(card, seed)
        with LOCK:
            if path != preview_path(key):
                raise HTTPException(409, "Cards folder changed during rendering")
            cards.read(ws.cfg, key)  # The card may have been deleted while rendering.
            atomic(path, raw)
            version = str(path.stat().st_mtime_ns)
        return dict(
            seed=seed,
            version=version,
            preview_url=f"/api/characters/{quote(key, safe='')}/portrait/preview?version={version}",
        )

    @app.get("/api/characters/{key}/portrait/preview")
    def get_preview(key: str, version: str | None = None):
        with LOCK:
            raw = checked_preview(key, version).read_bytes()
        return Response(
            raw, media_type="image/png", headers={"Cache-Control": "no-store"}
        )

    @app.delete("/api/characters/{key}/portrait/preview")
    def discard_preview(key: str, version: str | None = None):
        with LOCK:
            checked_preview(key, version).unlink()

    @app.post("/api/characters/{key}/portrait/apply")
    def apply_portrait(key: str, version: str | None = None):
        with LOCK:
            path = checked_preview(key, version)
            casting.set_avatar(ws, ws.cfg, key, path.read_bytes())
            path.unlink()
        return dict(applied=key)

    @app.get("/api/characters/{key}/casting")
    def casting_gallery(key: str):
        return casting.gallery(ws, key)

    @app.get("/api/characters/{key}/casting/image/{filename}")
    def casting_image(key: str, filename: str, thumb: bool = False):
        with LOCK:
            cfg = ws.cfg
            cards.read(cfg, key)
            path = datasets.picture(casting.folder(ws, cfg, key), filename)
            return Response(
                datasets.image_bytes(path, thumb),
                media_type="image/png",
                headers={"Cache-Control": "no-store"},
            )

    @app.post("/api/characters/{key}/casting/faces")
    async def roll_faces(key: str, request: casting.Faces = casting.Faces()):
        cfg = ws.cfg
        cards.read(cfg, key)
        return start(
            "casting:" + cards.slug(key),
            request.count,
            lambda job: casting.generate_faces(ws, cfg, key, request, job),
        )

    @app.post("/api/characters/{key}/casting/faces/{face_id}/select")
    def select_face(key: str, face_id: str):
        with LOCK:
            casting.select_face(ws, ws.cfg, key, face_id)
            return casting.gallery(ws, key)

    @app.delete("/api/characters/{key}/casting/faces/{face_id}")
    def remove_face(key: str, face_id: str):
        casting.delete_face(ws, key, face_id)
        return dict(deleted=face_id)

    @app.post("/api/characters/{key}/casting/outfits")
    async def render_looks(key: str, request: casting.Looks = casting.Looks()):
        cfg = ws.cfg
        ids = casting.indices(ws, cfg, key, request)
        return start(
            "casting:" + cards.slug(key),
            len(ids),
            lambda job: casting.generate_outfit_previews(ws, cfg, key, ids, job),
        )

    @app.post("/api/characters/{key}/casting/outfits/{outfit_id}/promote-stage1")
    def promote(key: str, outfit_id: str):
        return casting.promote_to_stage1(ws, key, outfit_id)

    @app.get("/api/characters/{key}/lint")
    def lint(key: str):
        return cards.lint(ws.cfg, character(key))

    @app.post("/api/lint")
    def preview(card: cards.Card):
        return cards.lint(ws.cfg, card.model_dump())

    @app.get("/api/datasets/{key}")
    def dataset(key: str):
        with LOCK:
            return {
                s: datasets.items(datasets.folder(ws.cfg, key, s))
                for s in datasets.STAGES
            }

    @app.get("/api/datasets/{key}/portrait")
    def portrait(key: str):
        path = cards.child(ws.data / "portraits", cards.safe(key) + ".png")
        return Response(datasets.image_bytes(path), media_type="image/png")

    @app.get("/api/datasets/{key}/{stage}/image/{filename}")
    def image(key: str, stage: str, filename: str, thumb: bool = False):
        path = datasets.picture(datasets.folder(ws.cfg, key, stage), filename)
        return Response(datasets.image_bytes(path, thumb), media_type="image/png")

    @app.put("/api/datasets/{key}/{stage}/caption/{filename}")
    def caption(key: str, stage: str, filename: str, caption: str = Body(embed=True)):
        with LOCK:
            path = datasets.folder(ws.cfg, key, stage)
            stem = cards.safe(filename).removesuffix(".png").removesuffix(".txt")
            if not datasets.picture(path, stem + ".png").is_file():
                raise HTTPException(404, "Frame missing")
            atomic(cards.child(path, stem + ".txt"), caption)

    @app.delete("/api/datasets/{key}/{stage}/item/{stem}")
    def remove(key: str, stage: str, stem: str):
        datasets.trash(datasets.folder(ws.cfg, key, stage), stem)

    @app.post("/api/datasets/{key}/{stage}/undo")
    def undo(key: str, stage: str):
        return datasets.undo(datasets.folder(ws.cfg, key, stage))

    @app.post("/api/datasets/{key}/generate/{stage}")
    async def generate(key: str, stage: Stage, options: comfy.Render):
        cfg = ws.cfg
        count = (
            1
            if stage == "portrait" or options.frame_index is not None
            else options.count
        )
        if options.stem and options.frame_index is None:
            raise HTTPException(400, "Specify a frame index")
        return start(
            "render:" + cards.slug(key),
            count,
            lambda j: datasets.generate(ws, cfg, key, stage, options, j),
        )

    @app.post("/api/datasets/{key}/merge-v2")
    def merge(key: str):
        return datasets.merge(ws.cfg, key)

    @app.post("/api/grader/run")
    async def grade(scenario: llm.Scenario):
        cfg = ws.cfg

        async def run(job):
            completed: list[str] = []
            errors: list[dict[str, str]] = []
            job["completed_ids"] = completed
            job["errors"] = errors
            for idx, key in enumerate(scenario.characters):
                if job.get("cancel"):
                    job["logs"].append("Batch cancelled")
                    break
                target_after = (idx + 1) * scenario.turns
                try:
                    uid = await llm.grade(ws, cfg, key, scenario, job)
                    completed.append(uid)
                except Exception as exc:
                    reason = str(exc)[:300] or type(exc).__name__
                    errors.append(dict(character=key, error=reason))
                    job["logs"].append(f"{key} · failed: {reason}")
                    job["current"] = target_after
            if not completed and errors:
                summary = "; ".join(
                    f"{e['character']}: {e['error']}" for e in errors[:3]
                )
                if len(errors) > 3:
                    summary += f" (+{len(errors) - 3} more)"
                raise RuntimeError(summary)
            return completed

        return start("grader", scenario.turns * len(scenario.characters), run)

    @app.get("/api/grader/runs")
    def reports():
        return llm.runs(ws)

    @app.get("/api/grader/runs/{uid}")
    def report(uid: str):
        return grader_history.detail(ws, uid)

    @app.delete("/api/grader/runs/{uid}")
    def delete_report(uid: str):
        return grader_history.delete(ws, uid)

    @app.post("/api/grader/runs/cleanup")
    def cleanup(request: grader_history.Cleanup):
        return grader_history.cleanup(ws, request)

    @app.get("/api/grader/runs/{uid}/card-diff")
    def card_diff(uid: str, against: str | None = None):
        return grader_history.diff(ws, uid, against)

    @app.post("/api/grader/runs/{uid}/restore")
    def restore(uid: str, revision: str | None = None):
        return grader_history.restore(ws, uid, revision)

    @app.post("/api/grader/runs/{uid}/tweak")
    async def tweak(uid: str, request: llm.TweakRequest):
        return await llm.tweak_from_report(ws, ws.cfg, uid, request)

    @app.post("/api/system/providers/{provider_id}/test")
    async def test_provider(provider_id: str):
        return await smoke_test(ws.cfg.provider(provider_id), ws.mock)

    @app.get("/api/drafter/concept-pools")
    def pools():
        return concepts.deck(ws)

    @app.put("/api/drafter/concept-pools")
    def update_pools(request: concepts.Pools):
        return concepts.deck(ws, request)

    @app.post("/api/drafter/roll-seeds")
    def roll(request: concepts.Roll):
        return concepts.roll(ws, request)

    @app.get("/api/drafter/constraint-presets")
    def constraint_presets():
        return concepts.presets(ws)

    @app.post("/api/drafter/constraint-presets")
    def save_constraint_preset(request: concepts.Preset):
        concepts.candidates(ws, concepts.Roll(**request.model_dump()))
        return concepts.presets(ws, save=request)

    @app.delete("/api/drafter/constraint-presets")
    def delete_constraint_preset(name: str):
        return concepts.presets(ws, delete=name)

    @app.post("/api/characters/{key}/local-refine")
    async def refine(key: str, request: draft.Draft):
        saved = cards.read(ws.cfg, key)
        if not request.card:
            request.card = saved
        elif request.card["data"]["name"] != saved["data"]["name"]:
            raise HTTPException(409, "Mismatched character")
        return await draft.step(ws, ws.cfg, 4, request)

    @app.post("/api/drafter/step/{index}")
    async def step(index: int, request: draft.Draft):
        if index not in range(1, 5):
            raise HTTPException(404, "Invalid pass")
        return await draft.step(ws, ws.cfg, index, request)

    @app.get("/api/drafter/presets")
    def drafter_presets():
        return draft.pass4_presets(ws.mock)

    def batch_resource(cfg):
        return "drafter:batch:" + cards.roster_id(cfg)

    @app.post("/api/drafter/batch")
    async def batch_start(request: draft.BatchRequest):
        concepts.candidates(ws, request.roll_request())
        cfg = ws.cfg
        started = start(
            batch_resource(cfg),
            draft.batch_total_steps(request),
            lambda j: draft.batch_generate(ws, cfg, request, j),
        )
        return dict(**started, batch_id=started["job_id"])

    @app.get("/api/drafter/batch/latest")
    def batch_latest():
        resource = batch_resource(ws.cfg)
        active = next(
            (
                j
                for j in jobs.values()
                if j["resource"] == resource and j["status"] in ("pending", "running")
            ),
            None,
        )
        latest = batches.latest(ws)
        if latest:
            batches.hydrate(ws, latest)
            if active and latest["batch_id"] == active["job_id"]:
                active = {**active, "items": latest["items"]}
        return dict(active_job=active, latest=latest)

    @app.get("/api/drafter/batches")
    def batch_history():
        return batches.summaries(ws)

    @app.get("/api/drafter/batches/{batch_id}")
    def batch_detail(batch_id: str):
        return batches.hydrate(ws, batches.load(ws, batch_id))

    @app.put("/api/drafter/batches/{batch_id}/keep")
    def keep(batch_id: str, name: str = Body(), kept: bool = Body()):
        batches.set_kept(ws, batch_id, name, kept)
        return dict(name=name, kept=kept)

    @app.post("/api/drafter/portrait")
    async def preview_avatar(card: cards.Card):
        data = card.model_dump()
        key = data["data"]["name"]
        raw = await render_portrait(data, random.randrange(2**48))
        atomic(cards.child(ws.data / "drafts", cards.safe(key) + ".png"), raw)
        return Response(raw, media_type="image/png")

    @app.post("/api/drafter/commit")
    def commit(card: cards.Card, portrait: bool = False):
        cfg = ws.cfg
        data = cards.canonical(card.model_dump(exclude_unset=True))
        key = data["data"]["name"]
        with LOCK:
            dest = cards.avatar(cfg, data)
            if dest.exists():
                raise HTTPException(409, "Choose an unused avatar filename")
            if portrait:
                raw = cards.child(
                    ws.data / "drafts", cards.safe(key) + ".png"
                ).read_bytes()
            else:
                from io import BytesIO
                from PIL import Image

                buf = BytesIO()
                Image.new("RGB", (768, 1152), "#222632").save(buf, "PNG")
                raw = buf.getvalue()
            png = cards.embed(raw, data)
            cards.save(cfg, key, data, True)
            try:
                atomic(dest, png)
            except Exception:
                cards.child(cfg.cards_dir, key + ".json").unlink()
                raise
        return data

    if (ROOT / "frontend/dist").is_dir():
        app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True))
    return app
