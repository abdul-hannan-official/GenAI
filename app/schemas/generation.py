"""Pydantic request and response schemas for Generative AI Studio APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

TEXT_CATEGORIES = (
    "Story Writing",
    "Email Writing",
    "Paragraph Generation",
    "Question Answering",
    "Text Summarization",
    "Blog Writing",
    "Creative Writing",
    "General AI Assistant",
)

WRITING_TONES = (
    "Professional",
    "Friendly",
    "Academic",
    "Creative",
    "Simple",
)

ASPECT_RATIOS = ("1:1", "16:9", "9:16", "4:3", "3:4")
IMAGE_DIMENSIONS = ("512x512", "1024x1024", "1024x768", "1280x720", "720x1280", "1792x1024", "1024x1792")
IMAGE_QUALITIES = ("standard", "hd")


class TextGenerateRequest(BaseModel):
    """Validated payload for POST /api/text/generate."""

    prompt: str = Field(..., min_length=1, max_length=8000, description="User prompt for text generation.")
    category: str = Field(default="General AI Assistant", description="Generation category.")
    tone: str = Field(default="Professional", description="Desired writing tone.")
    language: str = Field(default="English", min_length=2, max_length=64, description="Output language.")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0, description="Creativity / sampling temperature.")
    max_tokens: int = Field(default=1024, ge=64, le=4096, description="Maximum output tokens.")

    @field_validator("prompt")
    @classmethod
    def strip_prompt(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Prompt cannot be empty or whitespace only.")
        return cleaned

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str) -> str:
        if value not in TEXT_CATEGORIES:
            raise ValueError(f"Unsupported category. Choose one of: {', '.join(TEXT_CATEGORIES)}")
        return value

    @field_validator("tone")
    @classmethod
    def validate_tone(cls, value: str) -> str:
        if value not in WRITING_TONES:
            raise ValueError(f"Unsupported tone. Choose one of: {', '.join(WRITING_TONES)}")
        return value


class ImageGenerateRequest(BaseModel):
    """Validated payload for POST /api/image/generate."""

    prompt: str = Field(..., min_length=3, max_length=4000, description="Visual description for image generation.")
    aspect_ratio: str = Field(default="1:1", description="Requested image aspect ratio.")
    dimensions: str = Field(default="1024x1024", description="Target image dimensions (WxH).")
    quality: Literal["standard", "hd"] = Field(default="standard", description="Image quality level.")
    num_images: int = Field(default=1, ge=1, le=4, description="Number of images to generate (1-4).")

    @field_validator("prompt")
    @classmethod
    def strip_prompt(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Image prompt must contain at least 3 meaningful characters.")
        return cleaned

    @field_validator("aspect_ratio")
    @classmethod
    def validate_aspect_ratio(cls, value: str) -> str:
        if value not in ASPECT_RATIOS:
            raise ValueError(f"Unsupported aspect ratio. Choose one of: {', '.join(ASPECT_RATIOS)}")
        return value

    @field_validator("dimensions")
    @classmethod
    def validate_dimensions(cls, value: str) -> str:
        if value not in IMAGE_DIMENSIONS:
            raise ValueError(f"Unsupported dimensions. Choose one of: {', '.join(IMAGE_DIMENSIONS)}")
        return value


class GenerationItem(BaseModel):
    """Serialized representation of a saved generation record."""

    id: int
    generation_type: Literal["text", "image"]
    prompt: str
    content: str | None = None
    image_path: str | None = None
    image_url: str | None = None
    image_data_url: str | None = None
    download_url: str | None = None
    provider: str
    model_name: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class TextGenerateResponse(BaseModel):
    """Response returned after generating text."""

    generation: GenerationItem


class ImageGenerateResponse(BaseModel):
    """Response returned after generating one or more images."""

    generations: list[GenerationItem]
    count: int


class HistoryListResponse(BaseModel):
    """Paginated list of history records."""

    items: list[GenerationItem]
    total: int
    limit: int
    offset: int


class DeleteResponse(BaseModel):
    """Response returned after deleting one or all history records."""

    deleted_count: int
    message: str


class DailyActivityPoint(BaseModel):
    """Daily generation counts for dashboard visualization."""

    date: str
    label: str
    text_count: int
    image_count: int
    total: int


class DashboardStatsResponse(BaseModel):
    """Aggregated statistics computed directly from SQLite records."""

    total_generations: int
    total_text_generations: int
    total_image_generations: int
    text_percentage: float
    image_percentage: float
    daily_activity: list[DailyActivityPoint]
    recent_generations: list[GenerationItem]


class ProviderStatus(BaseModel):
    """Safe, secret-free configuration status for an AI provider."""

    provider: str
    model: str
    configured: bool
    env_var_hint: str


class HealthResponse(BaseModel):
    """Response for GET /api/health."""

    status: Literal["ok", "degraded"]
    app_name: str
    version: str
    database_connected: bool
    text_provider: ProviderStatus
    image_provider: ProviderStatus
    timestamp: datetime


class SettingsStatusResponse(BaseModel):
    """Detailed read-only configuration status for the Settings screen."""

    app_name: str
    version: str
    database_connected: bool
    request_timeout_seconds: int
    text_provider: ProviderStatus
    image_provider: ProviderStatus
    supported_text_providers: list[str]
    supported_image_providers: list[str]
    configured_providers: dict[str, bool] = Field(default_factory=dict)
    openrouter_model: str = "openrouter/free"
    gemini_text_model: str = "gemini-2.5-flash"
    gemini_image_model: str = "imagen-3.0-generate-002"
