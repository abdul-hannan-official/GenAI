"""Automated API, persistence, validation, and security tests for Generative AI Studio."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.database import Base, get_db
from app.main import app
from app.services.ai_providers import (
    GeneratedImageData,
    ImageGenerationResult,
    ImageProvider,
    TextGenerationResult,
    TextProvider,
)
from app.services.image_service import generate_and_store_images
from app.services.text_service import generate_and_store_text
from app.schemas.generation import ImageGenerateRequest, TextGenerateRequest


class _FakeTextProvider(TextProvider):
    """Test double simulating a real LLM provider response."""

    provider_name = "gemini"

    async def generate_text(
        self,
        *,
        prompt: str,
        system_instruction: str,
        temperature: float,
        max_tokens: int,
    ) -> TextGenerationResult:
        return TextGenerationResult(
            text=f"Generated story response for: {prompt}",
            provider=self.provider_name,
            model="gemini-2.5-flash",
        )


class _FakeImageProvider(ImageProvider):
    """Test double returning valid PNG bytes for verifying image storage & download."""

    provider_name = "gemini_imagen"

    async def generate_images(
        self,
        *,
        prompt: str,
        aspect_ratio: str,
        dimensions: str,
        quality: str,
        num_images: int,
    ) -> ImageGenerationResult:
        images: list[GeneratedImageData] = []
        for idx in range(num_images):
            buf = io.BytesIO()
            img = Image.new("RGB", (64, 64), color=(30 + idx * 40, 120, 200))
            img.save(buf, format="PNG")
            images.append(GeneratedImageData(data=buf.getvalue(), mime_type="image/png"))
        return ImageGenerationResult(
            images=images,
            provider=self.provider_name,
            model="imagen-3.0-generate-002",
        )


@pytest.fixture()
def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provide an isolated SQLite DB and generated_images directory per test."""
    db_file = tmp_path / "test_studio.db"
    images_dir = tmp_path / "generated_images"
    images_dir.mkdir(parents=True, exist_ok=True)

    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_settings = Settings(
        app_name="Generative AI Studio",
        app_version="1.0.0",
        host="127.0.0.1",
        port=8000,
        database_url=f"sqlite:///{db_file}",
        generated_images_dir=images_dir,
        frontend_dir=Path(__file__).resolve().parent.parent / "frontend",
        request_timeout_seconds=30,
        text_provider="gemini",
        image_provider="gemini_imagen",
        gemini_api_key="",
        gemini_text_model="gemini-2.5-flash",
        gemini_image_model="imagen-3.0-generate-002",
        openrouter_api_key=None,
        openrouter_text_model="openrouter/free",
        openrouter_base_url="https://openrouter.ai/api/v1",
        openai_api_key="",
        openai_base_url="https://api.openai.com/v1",
        openai_text_model="gpt-4o-mini",
        openai_image_model="dall-e-3",
        huggingface_api_key="",
        huggingface_image_model="black-forest-labs/FLUX.1-schnell",
        stability_api_key="",
        stability_image_model="core",
    )

    monkeypatch.setattr("app.routes.text.settings", test_settings)
    monkeypatch.setattr("app.routes.image.settings", test_settings)
    monkeypatch.setattr("app.routes.history.settings", test_settings)
    monkeypatch.setattr("app.routes.system.settings", test_settings)
    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as client:
        yield client, TestingSessionLocal, test_settings

    app.dependency_overrides.clear()
    engine.dispose()


def test_health_and_settings_endpoints(test_env, monkeypatch):
    client, _, test_settings = test_env
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["database_connected"] is True
    assert body["text_provider"]["configured"] is False
    assert body["image_provider"]["configured"] is False
    assert body["text_provider"]["env_var_hint"] == "GEMINI_API_KEY"

    # Verify secret key values are never exposed even when both Gemini & OpenRouter are configured
    secret_settings = Settings(
        **{
            **test_settings.__dict__,
            "gemini_api_key": "AIzaSySecretTestValue987654",
            "openrouter_api_key": "sk-or-v1-secret-openrouter-value-12345",
        }
    )
    monkeypatch.setattr("app.routes.system.settings", secret_settings)
    settings_resp = client.get("/api/settings/status")
    assert settings_resp.status_code == 200
    data = settings_resp.json()
    assert data["text_provider"]["configured"] is True
    assert data["configured_providers"]["gemini"] is True
    assert data["configured_providers"]["openrouter"] is True
    assert "AIzaSySecretTestValue987654" not in settings_resp.text
    assert "sk-or-v1-secret-openrouter-value-12345" not in settings_resp.text
    assert "gemini" in data["supported_text_providers"]
    assert "openrouter" in data["supported_text_providers"]


def test_unconfigured_providers_return_clear_503_not_fake_success(test_env):
    client, _, _ = test_env

    text_resp = client.post(
        "/api/text/generate",
        json={
            "prompt": "Write a short story about a robot discovering Earth.",
            "category": "Story Writing",
            "tone": "Creative",
            "language": "English",
            "temperature": 0.7,
            "max_tokens": 512,
        },
    )
    assert text_resp.status_code == 503
    assert text_resp.json()["error_code"] == "provider_not_configured"
    assert "GEMINI_API_KEY" in text_resp.json()["detail"]

    img_resp = client.post(
        "/api/image/generate",
        json={
            "prompt": "A futuristic city at sunset",
            "aspect_ratio": "16:9",
            "dimensions": "1280x720",
            "quality": "standard",
            "num_images": 1,
        },
    )
    assert img_resp.status_code == 503
    assert img_resp.json()["error_code"] == "provider_not_configured"


def test_request_validation_rejects_invalid_inputs(test_env):
    client, _, _ = test_env

    bad_text = client.post(
        "/api/text/generate",
        json={"prompt": "   ", "category": "InvalidCategory"},
    )
    assert bad_text.status_code == 422

    bad_img = client.post(
        "/api/image/generate",
        json={"prompt": "hi", "aspect_ratio": "99:1", "num_images": 10},
    )
    assert bad_img.status_code == 422


@pytest.mark.anyio
async def test_full_persistence_dashboard_history_and_download(test_env):
    client, SessionMaker, test_settings = test_env

    # Persist real service outputs via provider overrides
    with SessionMaker() as db:
        text_item = await generate_and_store_text(
            TextGenerateRequest(
                prompt="Write a short story about a robot discovering Earth.",
                category="Story Writing",
                tone="Creative",
                language="English",
                temperature=0.8,
                max_tokens=512,
            ),
            db,
            config=test_settings,
            provider_override=_FakeTextProvider(),
        )
        image_items = await generate_and_store_images(
            ImageGenerateRequest(
                prompt="A futuristic city at sunset",
                aspect_ratio="16:9",
                dimensions="1280x720",
                quality="hd",
                num_images=2,
            ),
            db,
            config=test_settings,
            provider_override=_FakeImageProvider(),
        )

    assert text_item.id > 0
    assert len(image_items) == 2

    # Verify Dashboard stats reflect real DB rows
    stats = client.get("/api/dashboard/stats")
    assert stats.status_code == 200
    s = stats.json()
    assert s["total_generations"] == 3
    assert s["total_text_generations"] == 1
    assert s["total_image_generations"] == 2
    assert len(s["daily_activity"]) == 7
    assert len(s["recent_generations"]) == 3

    # Verify History listing & filtering
    all_hist = client.get("/api/history").json()
    assert all_hist["total"] == 3

    text_hist = client.get("/api/history?type=text").json()
    assert text_hist["total"] == 1
    assert text_hist["items"][0]["id"] == text_item.id

    img_hist = client.get("/api/history?type=image").json()
    assert img_hist["total"] == 2

    # Verify single record fetch
    single = client.get(f"/api/history/{text_item.id}")
    assert single.status_code == 200
    assert "robot discovering Earth" in single.json()["prompt"]

    # Verify generated image download & path traversal rejection
    first_img = image_items[0]
    img_download = client.get(first_img.download_url)
    assert img_download.status_code == 200
    assert img_download.headers["content-type"] == "image/png"
    assert "attachment" in img_download.headers.get("content-disposition", "")

    traversal = client.get("/api/images/..%2F..%2Fetc%2Fpasswd")
    assert traversal.status_code == 404

    # Verify individual deletion cleans up image file on disk
    filename = Path(first_img.image_path).name
    assert (test_settings.generated_images_dir / filename).is_file()
    del_one = client.delete(f"/api/history/{first_img.id}")
    assert del_one.status_code == 200
    assert not (test_settings.generated_images_dir / filename).is_file()

    # Verify clear all history
    del_all = client.delete("/api/history")
    assert del_all.status_code == 200
    assert del_all.json()["deleted_count"] == 2
    assert client.get("/api/history").json()["total"] == 0


def test_openrouter_missing_key_returns_503(test_env, monkeypatch):
    client, _, test_settings = test_env
    or_settings = Settings(**{**test_settings.__dict__, "text_provider": "openrouter", "openrouter_api_key": None})
    monkeypatch.setattr("app.routes.text.settings", or_settings)
    monkeypatch.setattr("app.routes.system.settings", or_settings)

    health = client.get("/api/health").json()
    assert health["text_provider"]["provider"] == "openrouter"
    assert health["text_provider"]["model"] == "openrouter/free"
    assert health["text_provider"]["configured"] is False
    assert health["text_provider"]["env_var_hint"] == "OPENROUTER_API_KEY"

    resp = client.post(
        "/api/text/generate",
        json={
            "prompt": "Explain diffusion models in two sentences.",
            "category": "Question Answering",
            "tone": "Academic",
            "language": "English",
            "temperature": 0.6,
            "max_tokens": 256,
        },
    )
    assert resp.status_code == 503
    assert resp.json()["error_code"] == "provider_not_configured"
    assert "OPENROUTER_API_KEY" in resp.json()["detail"]


def test_openrouter_text_generation_and_error_handling_mocked(test_env, monkeypatch):
    import httpx

    client, _, test_settings = test_env
    or_settings = Settings(
        **{
            **test_settings.__dict__,
            "text_provider": "openrouter",
            "openrouter_api_key": "sk-or-v1-test-mock-key-000",
            "openrouter_text_model": "openrouter/free",
        }
    )
    monkeypatch.setattr("app.routes.text.settings", or_settings)
    monkeypatch.setattr("app.routes.system.settings", or_settings)

    captured: dict = {}

    class _MockAsyncClient:
        mode = "ok"

        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, json=None, headers=None):
            captured["url"] = url
            captured["json"] = json
            captured["headers"] = headers
            req = httpx.Request("POST", url)
            if self.mode == "ok":
                return httpx.Response(
                    200,
                    request=req,
                    json={
                        "model": "meta-llama/llama-3.3-70b-instruct:free",
                        "choices": [
                            {"message": {"role": "assistant", "content": "Diffusion models denoise Gaussian static step by step."}}
                        ],
                    },
                )
            if self.mode == "rate_limit":
                return httpx.Response(
                    429,
                    request=req,
                    json={"error": {"message": "Rate limit exceeded on free tier."}},
                )
            raise httpx.ReadTimeout("Simulated timeout", request=req)

    monkeypatch.setattr("app.services.ai_providers.httpx.AsyncClient", _MockAsyncClient)

    # 1) Mocked success + SQLite persistence
    ok_resp = client.post(
        "/api/text/generate",
        json={
            "prompt": "How do diffusion models work?",
            "category": "Question Answering",
            "tone": "Academic",
            "language": "English",
            "temperature": 0.5,
            "max_tokens": 300,
        },
    )
    assert ok_resp.status_code == 201
    gen = ok_resp.json()["generation"]
    assert gen["provider"] == "openrouter"
    assert gen["model_name"] == "meta-llama/llama-3.3-70b-instruct:free"
    assert "denoise Gaussian static" in gen["content"]
    assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer sk-or-v1-test-mock-key-000"
    assert captured["json"]["model"] == "openrouter/free"
    assert captured["json"]["temperature"] == 0.5
    assert captured["json"]["max_tokens"] == 300

    # Verify saved accurately in SQLite history
    hist_item = client.get(f"/api/history/{gen['id']}").json()
    assert hist_item["provider"] == "openrouter"
    assert hist_item["model_name"] == "meta-llama/llama-3.3-70b-instruct:free"

    # 2) Mocked HTTP 429 rate-limit error handling
    _MockAsyncClient.mode = "rate_limit"
    rl_resp = client.post(
        "/api/text/generate",
        json={"prompt": "Trigger rate limit", "category": "General AI Assistant"},
    )
    assert rl_resp.status_code == 429
    assert rl_resp.json()["error_code"] == "rate_limited"
    assert "OpenRouter" in rl_resp.json()["detail"]

    # 3) Mocked timeout error handling
    _MockAsyncClient.mode = "timeout"
    to_resp = client.post(
        "/api/text/generate",
        json={"prompt": "Trigger timeout", "category": "General AI Assistant"},
    )
    assert to_resp.status_code == 504
    assert to_resp.json()["error_code"] == "provider_timeout"
    assert "OpenRouter" in to_resp.json()["detail"]


def test_pollinations_free_image_generation_mocked(test_env, monkeypatch):
    import httpx

    client, _, test_settings = test_env
    poll_settings = Settings(
        **{
            **test_settings.__dict__,
            "image_provider": "pollinations",
            "pollinations_image_model": "flux",
            "pollinations_api_key": "",
        }
    )
    monkeypatch.setattr("app.routes.image.settings", poll_settings)
    monkeypatch.setattr("app.routes.system.settings", poll_settings)

    # Keyless readiness check
    health = client.get("/api/health").json()
    assert health["image_provider"]["provider"] == "pollinations"
    assert health["image_provider"]["model"] == "flux"
    assert health["image_provider"]["configured"] is True

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(15, 110, 220)).save(buf, format="JPEG")
    sample_jpeg = buf.getvalue()
    captured: dict = {}

    class _MockPollinationsClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url, params=None, headers=None):
            captured["url"] = url
            captured["params"] = params
            req = httpx.Request("GET", url)
            return httpx.Response(
                200,
                request=req,
                content=sample_jpeg,
                headers={"content-type": "image/jpeg"},
            )

    monkeypatch.setattr("app.services.ai_providers.httpx.AsyncClient", _MockPollinationsClient)

    resp = client.post(
        "/api/image/generate",
        json={
            "prompt": "A serene blue mountain at dawn",
            "aspect_ratio": "16:9",
            "dimensions": "1280x720",
            "quality": "hd",
            "num_images": 1,
        },
    )
    assert resp.status_code == 201
    gens = resp.json()["generations"]
    assert len(gens) == 1
    assert gens[0]["provider"] == "pollinations"
    assert gens[0]["model_name"] == "flux"
    assert "image.pollinations.ai/prompt/" in captured["url"]
    assert captured["params"]["width"] == 1280
    assert captured["params"]["height"] == 720
    assert captured["params"]["enhance"] == "true"
