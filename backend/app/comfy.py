import asyncio
import io
import re

import httpx
from PIL import Image, ImageStat
from pydantic import BaseModel, Field

from .config import FIXTURES


class Render(BaseModel):
    count: int = Field(1, ge=1, le=24)
    frame_index: int | None = Field(None, ge=0)
    stem: str | None = None
    merged: bool = False
    seed_base: int | None = Field(None, ge=0, le=2**53 - 1)
    seed: int | None = Field(None, ge=0, le=2**53 - 1)
    codeformer_weight: float = Field(0.55, ge=0, le=1)
    facedetailer_denoise: float | None = Field(None, ge=0, le=1)
    fix_black: bool = True
    lora: str = ""
    strength: float = Field(0.72, ge=0, le=2)
    secondary: str = ""
    secondary_strength: float = Field(0.4, ge=0, le=2)


EDITORIAL_BEAUTY_SUFFIX = (
    "natural proportional mouth and facial features, "
    "crisp symmetrical eyes with clear focused pupils, "
    "luminous smooth even complexion, glossy well-styled hair, "
    "flattering soft diffused beauty lighting, crisp focus."
)


def format_outfit(outfit: dict) -> str:
    top, bottom, shoes = (
        str(outfit.get(k) or "").strip() for k in ("top", "bottom", "footwear")
    )
    if re.match(r"^n/?a\b|^none$", bottom, re.I):
        bottom = ""
    return " and ".join(filter(None, (top, bottom, shoes)))


def outfit_lookbook_prompt(card, outfit: dict, index: int) -> str:
    visual = card["data"]["extensions"]["visual_profile"]
    subject = ", ".join(
        filter(None, (visual.get("core_visual"), visual.get("body_signature")))
    )
    framing = (
        "35mm full-body head-to-toe shot"
        if index % 2
        else "50mm three-quarter body shot"
    )
    setting = outfit.get("vibe") or "Soft daylight in a studio"
    return (
        f"Editorial fashion photograph, {framing} of {subject or 'an adult model'}, "
        f"wearing {format_outfit(outfit)}. {setting.rstrip('.')}. {EDITORIAL_BEAUTY_SUFFIX}"
    )


def signature_outfit(card) -> str:
    ext = (card or {}).get("data", {}).get("extensions", {})
    outfits = (ext.get("wardrobe_profile") or {}).get("outfits") or []
    if outfits and isinstance(outfits[0], dict):
        outfit = format_outfit(outfits[0])
        if outfit:
            return outfit
    train_outfits = (ext.get("visual_profile") or {}).get("lora_training_outfits") or []
    if train_outfits and str(train_outfits[0]).strip():
        return str(train_outfits[0]).strip()
    return "stylish contemporary evening attire"


def portrait_prompt(card) -> str:
    ext = (card or {}).get("data", {}).get("extensions", {})
    v = ext.get("visual_profile") or {}
    core = str(v.get("core_visual") or "").strip()
    body = str(v.get("body_signature") or "").strip()
    outfit = signature_outfit(card)
    subject = f"{core}, {body}" if body and body.lower() not in core.lower() else core
    return (
        "Editorial cinema photograph, 85mm chest-up portrait of a "
        f"{subject}, wearing {outfit}, looking directly at the camera with a warm alluring gaze "
        "and a soft natural closed-lip smile, rich warm atmospheric cinematic lighting with creamy "
        f"shallow depth of field bokeh background, {EDITORIAL_BEAUTY_SUFFIX}"
    )


def graph(
    cfg,
    stage,
    text,
    seed,
    options,
    source="",
    swap=True,
    *,
    face_hint="",
    width=896,
    height=1152,
):
    nodes = {}

    def node(kind, **inputs):
        key = str(len(nodes) + 1)
        nodes[key] = dict(class_type=kind, inputs=inputs)
        return [key, 0]

    model = node("UNETLoader", unet_name=cfg.unet, weight_dtype="default")
    clip = node("CLIPLoader", clip_name=cfg.encoder, type="lumina2", device="default")
    vae = node("VAELoader", vae_name=cfg.vae)
    if stage == "stage2":
        for name, value in [
            (options.lora, options.strength),
            (options.secondary, options.secondary_strength),
        ]:
            if name:
                model = node(
                    "LoraLoaderModelOnly",
                    model=model,
                    lora_name=name,
                    strength_model=value,
                )
    model = node("ModelSamplingAuraFlow", model=model, shift=8.0)
    positive = node("CLIPTextEncode", clip=clip, text=text)
    negative = node("ConditioningZeroOut", conditioning=positive)
    latent = node("EmptySD3LatentImage", width=width, height=height, batch_size=1)
    samples = node(
        "KSampler",
        model=model,
        positive=positive,
        negative=negative,
        latent_image=latent,
        seed=seed,
        steps=8,
        cfg=1.0,
        sampler_name="res_multistep",
        scheduler="simple",
        denoise=1.0,
    )
    image = node("VAEDecode", samples=samples, vae=vae)
    if stage == "stage1" and swap:
        image = node(
            "ReActorFaceSwap",
            enabled=True,
            input_image=image,
            source_image=node("LoadImage", image=source),
            swap_model="inswapper_128.onnx",
            facedetection="retinaface_resnet50",
            face_restore_model="codeformer-v0.1.0.pth",
            face_restore_visibility=1.0,
            codeformer_weight=options.codeformer_weight,
            detect_gender_input="no",
            detect_gender_source="no",
            input_faces_index="0",
            source_faces_index="0",
            console_log_level=1,
        )
    detector = node("UltralyticsDetectorProvider", model_name=cfg.detector)
    denoise = options.facedetailer_denoise
    if denoise is None:
        denoise = {"portrait": 0.30, "stage1": 0.22, "stage2": 0.28}[stage]
    fd_prefix = f"portrait of a {face_hint}, " if face_hint else ""
    fd_positive = node(
        "CLIPTextEncode",
        clip=clip,
        text=(
            f"{fd_prefix}crisp symmetrical eyes, clear dark focused pupils, clean natural iris color with "
            "subtle tiny catchlight, natural proportional mouth and lips, refined realistic facial "
            "proportions, smooth radiant even complexion, glossy well-styled hair, soft diffused editorial "
            "beauty lighting"
        ),
    )
    fd_negative = node("ConditioningZeroOut", conditioning=fd_positive)
    image = node(
        "FaceDetailer",
        image=image,
        model=model,
        clip=clip,
        vae=vae,
        positive=fd_positive,
        negative=fd_negative,
        bbox_detector=detector,
        guide_size=512,
        guide_size_for=True,
        max_size=1024,
        seed=seed + 17,
        steps=6,
        cfg=1.0,
        sampler_name="res_multistep",
        scheduler="simple",
        denoise=denoise,
        feather=10,
        noise_mask=True,
        force_inpaint=True,
        bbox_threshold=0.5,
        bbox_dilation=10,
        bbox_crop_factor=2.2,
        sam_detection_hint="center-1",
        sam_dilation=0,
        sam_threshold=0.93,
        sam_bbox_expansion=0,
        sam_mask_hint_threshold=0.7,
        sam_mask_hint_use_negative="False",
        drop_size=10,
        wildcard="",
        cycle=1,
    )
    node("SaveImage", images=image, filename_prefix="CharacterStudio")
    return nodes


def client(cfg, timeout=60):
    return httpx.AsyncClient(
        base_url=cfg.comfy_url.rstrip("/") + "/", timeout=timeout, trust_env=False
    )


async def status(cfg, mock):
    if mock:
        return dict(
            online=True,
            queue=0,
            loras=[
                "elena_zit.safetensors",
                "elena_v2_zit.safetensors",
                "julian_zit.safetensors",
            ],
        )
    try:
        async with client(cfg, 3) as http:
            info, queue = await asyncio.gather(
                http.get("object_info/LoraLoaderModelOnly"), http.get("queue")
            )
            names = info.raise_for_status().json()["LoraLoaderModelOnly"]["input"][
                "required"
            ]["lora_name"][0]
            q = queue.raise_for_status().json()
            return dict(
                online=True,
                queue=len(q["queue_running"]) + len(q["queue_pending"]),
                loras=names,
            )
    except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError):
        return dict(online=False, queue=None, loras=[])


async def submit(http, nodes):
    response = await http.post("prompt", json={"prompt": nodes})
    if response.is_error:
        raise ValueError("ComfyUI rejected graph: " + response.text[:600])
    pid = response.json()["prompt_id"]
    async with asyncio.timeout(1800):
        while True:
            await asyncio.sleep(1)
            result = (
                (await http.get("history/" + pid)).raise_for_status().json().get(pid)
            )
            if result:
                if result.get("status", {}).get("status_str") == "error":
                    raise ValueError(f"ComfyUI execution failed ({pid})")
                image = result["outputs"][str(len(nodes))]["images"][0]
                return (await http.get("view", params=image)).raise_for_status().content


async def render(
    cfg,
    mock,
    key,
    stage,
    text,
    seed,
    options,
    avatar,
    *,
    face_hint="",
    width=896,
    height=1152,
):
    if mock:
        await asyncio.sleep(0.04)
        if stage == "portrait":
            portraits = ("Elena", "Amara", "frame0", "Julian", "frame1", "frame2")
            path = FIXTURES / (portraits[seed % len(portraits)] + ".png")
        elif key == "Elena" or stage == "stage1":
            path = FIXTURES / f"frame{seed % 6}.png"
        else:
            path = FIXTURES / ("Julian.png" if key == "Julian" else "Amara.png")
        with Image.open(path) as image:
            buf = io.BytesIO()
            image.resize((width, height)).save(buf, "PNG")
            return buf.getvalue()
    async with client(cfg) as http:
        source = ""
        if stage == "stage1":
            response = await http.post(
                "upload/image",
                files={"image": ("studio.png", avatar.read_bytes(), "image/png")},
            )
            source = response.raise_for_status().json()["name"]
        for swap in (True, False):
            raw = await submit(
                http,
                graph(
                    cfg,
                    stage,
                    text,
                    seed,
                    options,
                    source,
                    swap,
                    face_hint=face_hint,
                    width=width,
                    height=height,
                ),
            )
            with Image.open(io.BytesIO(raw)) as image:
                if image.format != "PNG":
                    raise ValueError("Expected PNG output")
                if ImageStat.Stat(image.convert("L")).mean[0] > 3:
                    return raw
            if stage != "stage1" or not options.fix_black:
                break
        raise ValueError("Black frame rejected")
