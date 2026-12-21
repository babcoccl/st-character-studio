import json
import os
import tempfile
import time
from pathlib import Path
from threading import RLock
from typing import Literal
from urllib.parse import urlsplit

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
        # Windows can briefly deny replacement while the avatar is being read.
        for attempt in range(6):
            try:
                os.replace(temp, path)
                break
            except PermissionError as exc:
                if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 5:
                    raise
                time.sleep(0.02 * 2**attempt)
    finally:
        temp.unlink(missing_ok=True)


def public_url(value: str) -> str:
    url = urlsplit(value)
    if "@" not in url.netloc:
        return value
    return url._replace(netloc=url.netloc.rsplit("@", 1)[1]).geturl()


def local_prompts() -> dict:
    """Load optional gitignored local prompt overrides from prompts.local.json."""
    path = ROOT / "prompts.local.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_bytes())
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


class LLMProviderConfig(BaseModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    name: str = Field(min_length=1)
    provider_type: Literal["openai_http", "cli_command"] = "openai_http"
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    timeout_sec: float = Field(default=90, gt=0, le=3600)
    executable: str = ""
    args: list[str] = []
    input_mode: Literal["prompt_file", "stdin", "arg"] = "prompt_file"
    working_dir: str = ""
    env_overrides: dict[str, str] = {}

    @model_validator(mode="after")
    def validate_provider(self):
        if self.provider_type == "openai_http":
            url = urlsplit(self.base_url)
            if (
                url.scheme not in ("http", "https")
                or not url.hostname
                or not self.model.strip()
            ):
                raise ValueError("HTTP provider requires a base URL and model")
        else:
            if not self.executable.strip() or self.executable.lower().endswith(
                (".bat", ".cmd")
            ):
                raise ValueError("Choose a directly executable CLI program")
            placeholder = {"arg": "{prompt}", "prompt_file": "{prompt_file}"}.get(
                self.input_mode
            )
            if placeholder and sum(a.count(placeholder) for a in self.args) != 1:
                raise ValueError("Include exactly one " + placeholder + " in arguments")
        return self


def creative_cli():
    return LLMProviderConfig(
        id="devin_cli_astra",
        name="Devin CLI (Astra 6.3)",
        provider_type="cli_command",
        executable="devin",
        timeout_sec=180,
        args=[
            "--model",
            "gpt-6-3-astra-medium",
            "--verbosity",
            "0",
            "--respect-workspace-trust",
            "false",
            "--prompt-file",
            "{prompt_file}",
            "-p",
        ],
    )


class Routing(BaseModel):
    drafter_pass_1_3_provider_id: str = "devin_cli_astra"
    drafter_pass_4_provider_id: str = "local_gemma4"
    playtest_provider_id: str = "local_gemma4"
    grader_provider_id: str = "local_gemma4"
    fallback_provider_id: str = "local_gemma4"
    auto_fallback_on_error: bool = True


def catalog_path(cards_dir):
    return cards_dir / "wardrobe_catalog" / "wardrobe_catalog.json"


class Settings(BaseModel):
    cards_dir: Path = Path(DEFAULTS["CARDS_DIR"])
    st_chars_dir: Path = Path(DEFAULTS["ST_CHARS_DIR"])
    campaigns_dir: Path = Field(
        default_factory=lambda data: data["cards_dir"] / "campaigns"
    )
    st_worlds_dir: Path = Field(
        default_factory=lambda data: data["st_chars_dir"].parent / "worlds"
    )
    lora_datasets_dir: Path = Path(DEFAULTS["LORA_DATASETS_DIR"])
    wardrobe_catalog_path: Path = Field(
        default_factory=lambda data: catalog_path(data["cards_dir"])
    )
    preferences_path: Path = Path(DEFAULTS["PREFERENCES_PATH"])
    tier_deck_path: Path = Path(DEFAULTS["TIER_DECK_PATH"])
    comfy_url: str = Field(default=DEFAULTS["COMFY_URL"], pattern=r"^https?://")
    unet: str = "z_image_turbo_bf16.safetensors"
    encoder: str = "qwen_3_4b.safetensors"
    vae: str = "ae.safetensors"
    detector: str = "bbox/face_yolov8m.pt"
    llm_providers: list[LLMProviderConfig] = [
        LLMProviderConfig(
            id="local_gemma4",
            name="Local Gemma-4-26B",
            base_url=DEFAULTS["LLM_BASE_URL"],
            model=DEFAULTS["LLM_MODEL"],
            api_key=DEFAULTS["LLM_API_KEY"],
        ),
        creative_cli(),
    ]
    routing: Routing = Routing()

    @model_validator(mode="before")
    @classmethod
    def migrate_profiles(cls, values):
        if "profiles" not in values or "llm_providers" in values:
            return values
        providers = [
            dict(
                id=f"profile_{i}",
                name=p["name"],
                base_url=p["url"],
                model=p["model"],
                api_key=p.get("key", ""),
            )
            for i, p in enumerate(values["profiles"])
        ]
        return {
            **values,
            "llm_providers": [*providers, creative_cli()],
            "routing": dict(
                drafter_pass_1_3_provider_id=f"profile_{values.get('drafting', 0)}",
                drafter_pass_4_provider_id="profile_0",
                playtest_provider_id=f"profile_{values.get('playtest', 0)}",
                grader_provider_id=f"profile_{values.get('grading', 0)}",
                fallback_provider_id="profile_0",
            ),
        }

    def provider(self, provider_id):
        for provider in self.llm_providers:
            if provider.id == provider_id:
                return provider
        raise ValueError("Unknown provider: " + provider_id)

    @model_validator(mode="after")
    def check_routing(self):
        if len({p.id for p in self.llm_providers}) != len(self.llm_providers):
            raise ValueError("Provider IDs must be unique")
        for key, value in self.routing.model_dump().items():
            if key.endswith("_provider_id"):
                self.provider(value)
        return self


class Workspace:
    def __init__(self, data=None, mock=None):
        self.mock = DEFAULTS["MOCK_EXTERNAL"] == "1" if mock is None else mock
        raw_data = Path(data or DEFAULTS["STUDIO_DATA_DIR"])
        self.data = (
            raw_data.resolve()
            if data is not None or raw_data.is_absolute()
            else (ROOT / raw_data).resolve()
        )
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
            self.cfg.campaigns_dir = self.data / "campaigns"
            self.cfg.st_worlds_dir = self.data / "worlds"
            self.cfg.lora_datasets_dir = self.data / "datasets"
            self.cfg.wardrobe_catalog_path = FIXTURES / "wardrobe_catalog.json"
            self.cfg.preferences_path = FIXTURES / "preferences.json"
            self.cfg.tier_deck_path = FIXTURES / "tier_actions.json"

    def public(self):
        values = self.cfg.model_dump(mode="json")
        for profile in values["llm_providers"]:
            profile["api_key"] = ""
            profile["base_url"] = public_url(profile["base_url"])
            profile["env_overrides"] = {name: "" for name in profile["env_overrides"]}
        return {**values, "mock": self.mock}

    def update(self, cfg):
        with LOCK:
            if self.mock:
                for name in Settings.model_fields:
                    if isinstance(getattr(self.cfg, name), Path):
                        setattr(cfg, name, getattr(self.cfg, name))
            else:
                if cfg.wardrobe_catalog_path == catalog_path(self.cfg.cards_dir):
                    cfg.wardrobe_catalog_path = catalog_path(cfg.cards_dir)
                if cfg.campaigns_dir == self.cfg.cards_dir / "campaigns":
                    cfg.campaigns_dir = cfg.cards_dir / "campaigns"
                if cfg.st_worlds_dir == self.cfg.st_chars_dir.parent / "worlds":
                    cfg.st_worlds_dir = cfg.st_chars_dir.parent / "worlds"
            previous = {p.id: p for p in self.cfg.llm_providers}
            for profile in cfg.llm_providers:
                old = previous.get(profile.id)
                if not old or profile.provider_type != old.provider_type:
                    continue
                if profile.base_url == public_url(old.base_url):
                    profile.base_url = old.base_url
                if profile.base_url == old.base_url and not profile.api_key:
                    profile.api_key = old.api_key
                if profile.executable == old.executable:
                    for name, value in profile.env_overrides.items():
                        if not value:
                            profile.env_overrides[name] = old.env_overrides.get(
                                name, ""
                            )
            atomic(self.file, cfg.model_dump(mode="json"))
            self.cfg = cfg
            return self.public()
