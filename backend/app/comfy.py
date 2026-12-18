import asyncio
import io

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


def graph(cfg, stage, text, seed, options, source="", swap=True):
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
    model = node("ModelSamplingAuraFlow", model=model, shift=3.0)
    positive = node("CLIPTextEncode", clip=clip, text=text)
    negative = node("ConditioningZeroOut", conditioning=positive)
    latent = node("EmptySD3LatentImage", width=768, height=1152, batch_size=1)
    samples = node(
        "KSampler",
        model=model,
        positive=positive,
        negative=negative,
        latent_image=latent,
        seed=seed,
        steps=9,
        cfg=1.0,
        sampler_name="euler",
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
    image = node(
        "FaceDetailer",
        image=image,
        model=model,
        clip=clip,
        vae=vae,
        positive=positive,
        negative=negative,
        bbox_detector=detector,
        guide_size=512,
        guide_size_for=True,
        max_size=1024,
        seed=seed,
        steps=9,
        cfg=1.0,
        sampler_name="euler",
        scheduler="simple",
        denoise=denoise,
        feather=5,
        noise_mask=True,
        force_inpaint=True,
        bbox_threshold=0.5,
        bbox_dilation=10,
        bbox_crop_factor=3.0,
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


async def render(cfg, mock, key, stage, text, seed, options, avatar):
    if mock:
        await asyncio.sleep(0.12)
        path = FIXTURES / (
            f"frame{seed % 6}.png"
            if key == "Elena"
            else "Julian.png"
            if key == "Julian"
            else "Amara.png"
        )
        with Image.open(path) as image:
            buf = io.BytesIO()
            image.resize((768, 1152)).save(buf, "PNG")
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
                http, graph(cfg, stage, text, seed, options, source, swap)
            )
            with Image.open(io.BytesIO(raw)) as image:
                if image.format != "PNG":
                    raise ValueError("Expected PNG output")
                if ImageStat.Stat(image.convert("L")).mean[0] > 3:
                    return raw
            if stage != "stage1" or not options.fix_black:
                break
        raise ValueError("Black frame rejected")
