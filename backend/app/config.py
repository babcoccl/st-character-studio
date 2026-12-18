import json
import os
import tempfile
from pathlib import Path
from threading import RLock

from dotenv import dotenv_values, load_dotenv
from pydantic import BaseModel, Field, model_validator

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "backend/tests/fixtures"
load_dotenv(ROOT / ".env")
DEFAULTS = {**dotenv_values(ROOT / ".env.example"), **os.environ}
LOCK = RLock()


def atomic(path: Path, content: bytes | str | dict):
    if isinstance(content, dict):
        content = json.dumps(content, ensure_ascii=False, indent=2) + "\n"
    if isinstance(content, str):
        content = content.encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=path.parent, delete=False, suffix=".tmp"
    ) as file:
        temp = Path(file.name)
        try:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        except Exception:
            file.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class Provider(BaseModel):
    name: str = Field(min_length=1)
    url: str = Field(pattern=r"^https?://[^/\s]+")
    model: str = Field(min_length=1)
    key: str = ""


class Settings(BaseModel):
    cards_dir: Path = Path(DEFAULTS["CARDS_DIR"])
    st_chars_dir: Path = Path(DEFAULTS["ST_CHARS_DIR"])
    lora_datasets_dir: Path = Path(DEFAULTS["LORA_DATASETS_DIR"])
    preferences_path: Path = Path(DEFAULTS["PREFERENCES_PATH"])
    tier_deck_path: Path = Path(DEFAULTS["TIER_DECK_PATH"])
    comfy_url: str = Field(default=DEFAULTS["COMFY_URL"], pattern=r"^https?://")
    unet: str = "z_image_turbo_bf16.safetensors"
    encoder: str = "qwen_3_4b.safetensors"
    vae: str = "ae.safetensors"
    detector: str = "bbox/face_yolov8m.pt"
    profiles: list[Provider] = [
        Provider(
            name="Local Gemma-4-26B",
            url=DEFAULTS["LLM_BASE_URL"],
            model=DEFAULTS["LLM_MODEL"],
            key=DEFAULTS["LLM_API_KEY"],
        )
    ]
    playtest: int = 0
    grading: int = 0
    drafting: int = 0

    @model_validator(mode="after")
    def check_indices(self):
        for index in (self.playtest, self.grading, self.drafting):
            if not 0 <= index < len(self.profiles):
                raise ValueError("Select a valid provider for each task")
        return self


class Workspace:
    def __init__(self, data=None, mock=None):
        self.mock = DEFAULTS["MOCK_EXTERNAL"] == "1" if mock is None else mock
        self.data = Path(data or DEFAULTS["STUDIO_DATA_DIR"]).resolve()
        if self.mock:
            self.data /= "mock"
        self.file = (
            self.data / "studio.config.json"
            if self.mock or data
            else ROOT / "studio.config.json"
        )
        self.cfg = Settings()
        if self.file.exists():
            self.cfg = Settings.model_validate_json(self.file.read_bytes())
        if self.mock:
            self.cfg.cards_dir = self.data / "cards"
            self.cfg.st_chars_dir = self.data / "avatars"
            self.cfg.lora_datasets_dir = self.data / "datasets"
            self.cfg.preferences_path = FIXTURES / "preferences.json"
            self.cfg.tier_deck_path = FIXTURES / "tier_actions.json"

    def public(self):
        values = self.cfg.model_dump(mode="json")
        for profile in values["profiles"]:
            profile["key"] = ""
        return {**values, "mock": self.mock}

    def update(self, cfg):
        with LOCK:
            if self.mock:
                for name in Settings.model_fields:
                    if isinstance(getattr(self.cfg, name), Path):
                        setattr(cfg, name, getattr(self.cfg, name))
            for i, profile in enumerate(cfg.profiles):
                if i < len(self.cfg.profiles):
                    old = self.cfg.profiles[i]
                    if profile.url == old.url and not profile.key:
                        profile.key = old.key
            atomic(self.file, cfg.model_dump(mode="json"))
            self.cfg = cfg
            return self.public()
