import io
import json
import random
import re
import shutil
import time
from uuid import uuid4

import yaml
from fastapi import HTTPException
from PIL import Image

from . import cards, comfy
from .cards import child, safe, slug
from .config import LOCK, atomic, FIXTURES

STAGES = {"stage1": "", "stage2": "_stage2_candidates", "v2": "_v2"}


def folder(cfg, key, stage):
    if stage not in STAGES:
        raise HTTPException(400, "Unknown stage")
    return child(cfg.lora_datasets_dir, slug(key) + STAGES[stage])


def picture(path, filename):
    if not filename.lower().endswith(".png"):
        raise HTTPException(400, "Expected PNG")
    return child(path, filename)


def image_bytes(path, thumb=False):
    if not path.is_file():
        raise HTTPException(404, "Image missing")
    if not thumb:
        return path.read_bytes()
    with Image.open(path) as img:
        buf = io.BytesIO()
        img.thumbnail((384, 576))
        img.save(buf, format="PNG")
        return buf.getvalue()


def items(path):
    frames = []
    for file in sorted(path.glob("*.png")):
        png = picture(path, file.name)
        txt = child(path, file.stem + ".txt")
        frames.append(
            dict(
                stem=file.stem,
                filename=file.name,
                caption=txt.read_text("utf-8-sig") if txt.is_file() else "",
                version=str(png.stat().st_mtime_ns),
            )
        )
    return dict(items=frames, trash=len(list(child(path, ".trash").glob("*/*.png"))))


def move_pair(src, dst, stem):
    paths = [
        (child(src, stem + suffix), child(dst, stem + suffix))
        for suffix in [".png", ".txt"]
    ]
    if any(b.exists() for a, b in paths):
        raise HTTPException(409, "A frame with that name already exists")
    if not paths[0][0].is_file():
        raise HTTPException(404, "Frame missing")
    dst.mkdir(parents=True, exist_ok=True)
    png, target = paths[0]
    txt, caption = paths[1]
    png.rename(target)
    try:
        if txt.is_file():
            txt.rename(caption)
    except Exception:
        target.rename(png)
        raise


def trash(path, stem):
    with LOCK:
        move_pair(path, child(path, ".trash") / str(time.time_ns()), safe(stem))


def undo(path):
    with LOCK:
        files = sorted(child(path, ".trash").glob("*/*.png"))
        if not files:
            raise HTTPException(404, "Trash empty")
        last = files[-1]
        if last.parent.is_symlink():
            raise HTTPException(400, "Invalid trash path")
        move_pair(last.parent, path, last.stem)
        last.parent.rmdir()
        return last.stem


def training(name, trigger, merged):
    train = dict(
        steps=1000 if merged else 900,
        batch_size=1,
        train_unet=True,
        train_text_encoder=False,
        gradient_checkpointing=True,
        noise_scheduler="flowmatch",
        optimizer="adamw8bit",
        lr=0.00012,
        dtype="bf16",
    )
    prompts = [
        f"{trigger}, {setting}"
        for setting in [
            "editorial portrait by a window",
            "walking on a city street, full body",
            "three quarter view in a library",
        ]
    ]
    process = dict(
        type="sd_trainer",
        training_folder="output",
        device="cuda:0",
        trigger_word=trigger,
        network=dict(type="lora", linear=16, linear_alpha=16),
        save=dict(
            dtype="float16", save_every=250 if merged else 300, max_step_saves_to_keep=4
        ),
        datasets=[
            dict(
                folder_path=f"datasets/{name}", caption_ext="txt", resolution=[512, 768]
            )
        ],
        train=train,
        model=dict(
            name_or_path="Tongyi-MAI/Z-Image-Turbo",
            arch="zimage",
            quantize=True,
            assistant_lora_path="ostris/zimage_turbo_training_adapter/zimage_turbo_training_adapter_v1.safetensors",
        ),
        sample=dict(
            sampler="flowmatch",
            sample_every=250,
            width=768,
            height=1152,
            prompts=prompts,
            seed=42,
            guidance_scale=1,
            sample_steps=9,
        ),
    )
    return yaml.safe_dump(
        dict(job="extension", config=dict(name=name + "_zit", process=[process])),
        sort_keys=False,
    )


def merge(cfg, key):
    with LOCK:
        trigger = cards.visual(cards.read(cfg, key))["trigger_word"]
        dest = folder(cfg, key, "v2")
        name = dest.name
        pending = dest.with_name(".build-" + uuid4().hex)
        backup = dest.with_name(".previous-" + uuid4().hex)
        out = child(dest.parent, name + "_zit.yaml")
        pending.mkdir(parents=True)
        try:
            for i, stage in enumerate(("stage1", "stage2"), 1):
                src = folder(cfg, key, stage)
                frames = items(src)["items"]
                if not frames:
                    raise HTTPException(400, "Keep at least one frame from each stage")
                for f in frames:
                    for suffix in [".png", ".txt"]:
                        source = child(src, f["stem"] + suffix)
                        if not source.is_file():
                            raise HTTPException(409, "Missing caption for " + f["stem"])
                        shutil.copyfile(source, pending / f"s{i}_{source.name}")
            if dest.exists():
                dest.rename(backup)
            try:
                pending.rename(dest)
                atomic(out, training(name, trigger, True))
            except Exception:
                if dest.exists():
                    dest.rename(pending)
                if backup.exists():
                    backup.rename(dest)
                raise
        finally:
            shutil.rmtree(pending, ignore_errors=True)
    return dict(
        commands=f'scp -r "{dest}" user@ubuntu:~/ai-toolkit/datasets/\nscp "{out}" user@ubuntu:~/ai-toolkit/config/\nssh user@ubuntu "cd ~/ai-toolkit && python run.py config/{out.name}"'
    )


async def generate(ws, cfg, key, stage, options, job):
    card = cards.read(cfg, key)
    v = cards.visual(card)
    path = folder(cfg, key, "stage1" if stage == "portrait" else stage)
    if options.merged:
        path = folder(cfg, key, "v2")
        prefix = {"stage1": "s1_", "stage2": "s2_"}.get(stage)
        if (
            not prefix
            or not options.stem
            or not options.stem.startswith(prefix)
            or not picture(path, options.stem + ".png").is_file()
        ):
            raise ValueError("Select an existing merged frame")
    if stage == "stage2":
        available = (await comfy.status(cfg, ws.mock))["loras"]
        expected = slug(key) + "_zit.safetensors"
        if not options.lora or options.lora == expected:
            options.lora = next(
                (
                    item
                    for item in available
                    if item.replace("\\", "/").split("/")[-1] == expected
                ),
                expected,
            )
        if options.lora not in available or (
            options.secondary and options.secondary not in available
        ):
            raise ValueError("Install the selected LoRA in ComfyUI")
    seed = options.seed if options.seed is not None else options.seed_base
    if seed is None:
        seed = random.randrange(2**48)
    outfits = v["lora_training_outfits"] or ["everyday clothes"]
    for n in range(job["total"]):
        index = options.frame_index if options.frame_index is not None else n
        stem = safe(options.stem or f"{index:03}")
        file = picture(path, stem + ".png")
        previous = file.stat().st_mtime_ns if file.exists() else None
        txt = child(path, stem + ".txt")
        promoted = (
            re.fullmatch(r"(?:s1_)?outfit_(\d+)_\d+", stem)
            if stage == "stage1"
            else None
        )
        pose = {
            "portrait": "85mm chest-up editorial portrait",
            "stage1": [
                "85mm chest-up portrait looking toward camera with a soft closed-lip smile",
                "50mm waist-up three-quarter shot standing relaxed",
                "35mm full-body head-to-toe standing shot showing full figure",
            ][index % 3],
            "stage2": [
                "35mm full-body head-to-toe standing shot showing full figure",
                "50mm three-quarter body shot",
            ][index % 2],
        }[stage]
        outfit = outfits[index % len(outfits)]
        caption = f"Editorial photograph of {v['trigger_word']}, {pose}, {v['core_visual']}, wearing {outfit}."
        if stage == "portrait":
            text = comfy.portrait_prompt(card)
            width, height = 896, 1152
        elif promoted:
            # The original outfit may have been replaced in both the card and gallery.
            caption = txt.read_text("utf-8-sig").strip() if txt.is_file() else ""
            if not caption:
                raise ValueError("Restore the lookbook caption before re-rolling")
            full_body = int(promoted[1]) % 2
            pose = (
                "35mm full-body head-to-toe shot"
                if full_body
                else "50mm three-quarter body shot"
            )
            text = (
                f"{caption} {pose}, {v['core_visual']}, {v['body_signature']}, "
                f"soft warm natural daylight, {comfy.EDITORIAL_BEAUTY_SUFFIX}"
            )
            width, height = (832, 1216) if full_body else (896, 1152)
        elif stage == "stage2":
            text = (
                f"Editorial cinema photograph, {pose} of {v['trigger_word']}, {v['core_visual']}, "
                f"{v['body_signature']}, wearing {outfit}, flattering warm interior lighting, "
                f"{comfy.EDITORIAL_BEAUTY_SUFFIX}"
            )
            width, height = (832, 1216) if "full-body" in pose else (896, 1152)
        else:
            text = (
                f"Editorial cinema photograph, {pose} of a {v['core_visual']}, "
                f"{v['body_signature']}, wearing {outfit}, soft warm natural daylight, "
                f"{comfy.EDITORIAL_BEAUTY_SUFFIX}"
            )
            width, height = (832, 1216) if "full-body" in pose else (896, 1152)
        job["logs"].append(f"{key} / {pose} / seed {seed + n}")
        raw = await comfy.render(
            cfg,
            ws.mock,
            key,
            stage,
            text,
            seed + n,
            options,
            cards.avatar(cfg, card),
            face_hint=v.get("core_visual", ""),
            width=width,
            height=height,
        )
        with LOCK:
            if stage == "portrait":
                atomic(child(ws.data / "portraits", key + ".png"), raw)
            else:
                if previous != (file.stat().st_mtime_ns if file.exists() else None):
                    raise ValueError("Frame changed during generation")
                old_caption = txt.read_bytes() if txt.exists() else None
                if promoted and (
                    not old_caption
                    or old_caption.decode("utf-8-sig").strip() != caption
                ):
                    raise ValueError("Caption changed during generation")
                if options.frame_index is None or old_caption is None:
                    atomic(txt, caption)
                try:
                    atomic(file, raw)
                except Exception:
                    if old_caption is None:
                        txt.unlink(missing_ok=True)
                    else:
                        atomic(txt, old_caption)
                    raise
                if stage == "stage1" and n == 0 and not options.merged:
                    atomic(
                        child(path.parent, path.name + "_zit.yaml"),
                        training(path.name, v["trigger_word"], False),
                    )
        job["current"] += 1


def seed_mock(ws):
    cfg = ws.cfg
    if (ws.data / ".seeded").exists():
        return
    for key in ["Elena", "Julian", "Amara"]:
        cards.save(cfg, key, json.loads((FIXTURES / f"{key}.json").read_bytes()))
        cards.sync(cfg, key, (FIXTURES / f"{key}.png").read_bytes())
    for i in range(6):
        path = folder(cfg, "Elena", "stage1" if i < 4 else "stage2")
        atomic(path / f"{i:03}.png", (FIXTURES / f"frame{i}.png").read_bytes())
        atomic(
            path / f"{i:03}.txt",
            "elena_moreau, "
            + [
                "bookshop, wool coat",
                "gallery, green knit",
                "river, navy blazer",
                "brown coat, Paris",
                "full body, dark green dress",
                "three-quarter view, leather jacket",
            ][i],
        )
    atomic(ws.data / ".seeded", "1")
