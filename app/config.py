"""Application configuration loaded from environment variables (.env).

All sensitive credentials (API keys) stay strictly on the backend and are
never exposed to the frontend.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Resolve project root directory: generative-ai-studio/
BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment variables from .env in project root (if present)
load_dotenv(BASE_DIR / ".env")


def _clean_env(name: str, default: str = "") -> str:
    """Read an environment variable and strip surrounding whitespace."""
    value = os.getenv(name, default)
    return value.strip() if value is not None else default


def _int_env(name: str, default: int) -> int:
    """Read an integer environment variable safely."""
    raw = _clean_env(name, str(default))
    try:
        return int(raw)
    except ValueError:
        return default


def _is_real_key(value: str | None) -> bool:
    """Return True if an API key appears configured (not empty or placeholder)."""
    if not value or not value.strip():
        return False
    lowered = value.strip().lower()
    placeholders = (
        "your_",
        "your-",
        "replace_with",
        "put_your",
        "placeholder",
        "changeme",
        "xxx",
    )
    return not any(token in lowered for token in placeholders)


@dataclass(frozen=True)
class Settings:
    """Centralized runtime settings for Generative AI Studio."""

    app_name: str
    app_version: str
    host: str
    port: int
    database_url: str
    generated_images_dir: Path
    frontend_dir: Path
    request_timeout_seconds: int

    # Modular AI Provider Selection
    text_provider: str
    image_provider: str

    # Google Gemini / Imagen
    gemini_api_key: str
    gemini_text_model: str
    gemini_image_model: str

    # OpenRouter (supports openrouter/free and many hosted models)
    openrouter_api_key: str | None
    openrouter_text_model: str
    openrouter_base_url: str

    # OpenAI (or OpenAI-compatible endpoints)
    openai_api_key: str
    openai_base_url: str
    openai_text_model: str
    openai_image_model: str

    # Hugging Face Inference API (optional image provider)
    huggingface_api_key: str
    huggingface_image_model: str

    # Stability AI (optional image provider)
    stability_api_key: str
    stability_image_model: str

    # Pollinations AI (free, keyless image provider)
    pollinations_image_model: str = "flux"
    pollinations_api_key: str = ""

    @property
    def gemini_configured(self) -> bool:
        """Whether a usable Google Gemini API key is configured."""
        return _is_real_key(self.gemini_api_key)

    @property
    def openrouter_configured(self) -> bool:
        """Whether a usable OpenRouter API key is configured."""
        return _is_real_key(self.openrouter_api_key)

    @property
    def text_provider_configured(self) -> bool:
        """Whether the active text provider has a usable API key configured."""
        provider = self.text_provider.lower()
        if provider == "gemini":
            return self.gemini_configured
        if provider == "openrouter":
            return self.openrouter_configured
        if provider == "openai":
            return _is_real_key(self.openai_api_key)
        return False

    @property
    def image_provider_configured(self) -> bool:
        """Whether the active image provider has a usable API key configured."""
        provider = self.image_provider.lower()
        if provider == "pollinations":
            return True
        if provider in ("gemini", "gemini_imagen", "imagen"):
            return self.gemini_configured
        if provider == "openai":
            return _is_real_key(self.openai_api_key)
        if provider == "huggingface":
            return _is_real_key(self.huggingface_api_key)
        if provider == "stability":
            return _is_real_key(self.stability_api_key)
        return False

    @property
    def active_text_model(self) -> str:
        """Return the model name configured for the active text provider."""
        provider = self.text_provider.lower()
        if provider == "openrouter":
            return self.openrouter_text_model
        if provider == "openai":
            return self.openai_text_model
        return self.gemini_text_model

    @property
    def active_image_model(self) -> str:
        """Return the model name configured for the active image provider."""
        provider = self.image_provider.lower()
        if provider == "pollinations":
            return self.pollinations_image_model
        if provider == "openai":
            return self.openai_image_model
        if provider == "huggingface":
            return self.huggingface_image_model
        if provider == "stability":
            return self.stability_image_model
        return self.gemini_image_model

    @property
    def provider_key_status(self) -> dict[str, bool]:
        """Secret-free readiness map for all supported providers."""
        return {
            "gemini": self.gemini_configured,
            "openrouter": self.openrouter_configured,
            "openai": _is_real_key(self.openai_api_key),
            "huggingface": _is_real_key(self.huggingface_api_key),
            "stability": _is_real_key(self.stability_api_key),
            "pollinations": True,
        }


def load_settings() -> Settings:
    """Construct Settings from the current process environment."""
    # Re-read .env if it exists without overriding explicit process env vars
    load_dotenv(BASE_DIR / ".env", override=False)

    is_serverless = bool(os.getenv("VERCEL"))
    runtime_root = Path("/tmp") if is_serverless else BASE_DIR

    default_db_path = runtime_root / "generative_ai_studio.db"
    raw_db_url = _clean_env("DATABASE_URL")
    if is_serverless and (not raw_db_url or raw_db_url.startswith("sqlite:///./")):
        database_url = f"sqlite:///{default_db_path}"
    else:
        database_url = raw_db_url or f"sqlite:///{default_db_path}"

    images_dir_raw = _clean_env("GENERATED_IMAGES_DIR", str(runtime_root / "generated_images"))
    images_dir = Path(images_dir_raw)
    if not images_dir.is_absolute():
        images_dir = runtime_root / images_dir
    images_dir.mkdir(parents=True, exist_ok=True)

    # Allow GOOGLE_API_KEY as a fallback alias for GEMINI_API_KEY
    gemini_key = _clean_env("GEMINI_API_KEY") or _clean_env("GOOGLE_API_KEY")
    openrouter_key = _clean_env("OPENROUTER_API_KEY") or None

    return Settings(
        app_name="Generative AI Studio",
        app_version="1.0.0",
        host=_clean_env("APP_HOST", "127.0.0.1"),
        port=_int_env("APP_PORT", 8000),
        database_url=database_url,
        generated_images_dir=images_dir,
        frontend_dir=BASE_DIR / "frontend",
        request_timeout_seconds=max(10, _int_env("AI_REQUEST_TIMEOUT", 90)),
        text_provider=_clean_env("TEXT_PROVIDER", "gemini").lower(),
        image_provider=_clean_env("IMAGE_PROVIDER", "gemini_imagen").lower(),
        gemini_api_key=gemini_key,
        gemini_text_model=_clean_env("GEMINI_TEXT_MODEL", "gemini-2.5-flash"),
        gemini_image_model=_clean_env("GEMINI_IMAGE_MODEL", "imagen-3.0-generate-002"),
        openrouter_api_key=openrouter_key,
        openrouter_text_model=_clean_env("OPENROUTER_TEXT_MODEL", "openrouter/free"),
        openrouter_base_url=_clean_env("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/"),
        openai_api_key=_clean_env("OPENAI_API_KEY"),
        openai_base_url=_clean_env("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
        openai_text_model=_clean_env("OPENAI_TEXT_MODEL", "gpt-4o-mini"),
        openai_image_model=_clean_env("OPENAI_IMAGE_MODEL", "dall-e-3"),
        huggingface_api_key=_clean_env("HUGGINGFACE_API_KEY") or _clean_env("HF_TOKEN"),
        huggingface_image_model=_clean_env(
            "HUGGINGFACE_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell"
        ),
        stability_api_key=_clean_env("STABILITY_API_KEY"),
        stability_image_model=_clean_env("STABILITY_IMAGE_MODEL", "core"),
        pollinations_image_model=_clean_env("POLLINATIONS_IMAGE_MODEL", "flux"),
        pollinations_api_key=_clean_env("POLLINATIONS_API_KEY"),
    )


settings = load_settings()
