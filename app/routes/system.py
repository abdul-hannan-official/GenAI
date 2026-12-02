"""System health and safe (secret-free) configuration status endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter

from app.config import settings
from app.database import check_db_connection
from app.schemas.generation import HealthResponse, ProviderStatus, SettingsStatusResponse
from app.services.ai_providers import env_var_hint_for_provider

router = APIRouter(prefix="/api", tags=["System"])


def _build_provider_statuses() -> tuple[ProviderStatus, ProviderStatus]:
    """Return masked status objects without exposing any secret API keys."""
    text_status = ProviderStatus(
        provider=settings.text_provider,
        model=settings.active_text_model,
        configured=settings.text_provider_configured,
        env_var_hint=env_var_hint_for_provider(settings.text_provider),
    )
    image_status = ProviderStatus(
        provider=settings.image_provider,
        model=settings.active_image_model,
        configured=settings.image_provider_configured,
        env_var_hint=env_var_hint_for_provider(settings.image_provider),
    )
    return text_status, image_status


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check backend health, database status, and AI provider readiness",
)
def health_check() -> HealthResponse:
    """Return application liveness, database connectivity, and provider readiness."""
    db_ok = check_db_connection()
    text_status, image_status = _build_provider_statuses()
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        version=settings.app_version,
        database_connected=db_ok,
        text_provider=text_status,
        image_provider=image_status,
        timestamp=datetime.now(timezone.utc),
    )


@router.get(
    "/settings/status",
    response_model=SettingsStatusResponse,
    summary="Return read-only provider and runtime settings status (never exposes keys)",
)
def settings_status() -> SettingsStatusResponse:
    """Expose non-sensitive configuration metadata for the Settings UI."""
    db_ok = check_db_connection()
    text_status, image_status = _build_provider_statuses()
    return SettingsStatusResponse(
        app_name=settings.app_name,
        version=settings.app_version,
        database_connected=db_ok,
        request_timeout_seconds=settings.request_timeout_seconds,
        text_provider=text_status,
        image_provider=image_status,
        supported_text_providers=["gemini", "openrouter", "openai"],
        supported_image_providers=["pollinations", "gemini_imagen", "openai", "huggingface", "stability"],
        configured_providers=settings.provider_key_status,
        openrouter_model=settings.openrouter_text_model,
        gemini_text_model=settings.gemini_text_model,
        gemini_image_model=settings.gemini_image_model,
    )
