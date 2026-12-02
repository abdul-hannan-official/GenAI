"""Image generation service: provider dispatch, image validation, secure storage, and DB persistence."""

from __future__ import annotations

import base64
import io
import json
import re
import uuid
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from sqlalchemy.orm import Session

from app.config import Settings, settings
from app.models.generation import Generation
from app.schemas.generation import GenerationItem, ImageGenerateRequest
from app.services.ai_providers import (
    GeminiTextProvider,
    ImageProvider,
    ProviderAPIError,
    get_image_provider,
)
from app.services.text_service import serialize_generation

SAFE_FILENAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.(png|jpg|jpeg|webp)$")


def validate_and_normalize_image(raw_bytes: bytes) -> tuple[bytes, int, int]:
    """Validate raw image bytes with Pillow and convert to clean PNG bytes.

    Raises ProviderAPIError if the payload is not a genuine, decodable image.
    """
    if not raw_bytes or len(raw_bytes) < 64:
        raise ProviderAPIError("Upstream provider returned empty or truncated image data.")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as verify_img:
            verify_img.verify()

        with Image.open(io.BytesIO(raw_bytes)) as img:
            width, height = img.size
            if width < 16 or height < 16:
                raise ProviderAPIError("Generated image dimensions are unexpectedly small.")

            output = io.BytesIO()
            normalized = img.convert("RGBA") if img.mode in ("RGBA", "LA", "P") else img.convert("RGB")
            normalized.save(output, format="PNG")
            return output.getvalue(), width, height
    except ProviderAPIError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ProviderAPIError(
            f"Upstream provider did not return a valid image file: {exc}"
        ) from exc


def resolve_safe_image_path(filename: str, images_dir: Path | None = None) -> Path | None:
    """Resolve an image filename strictly inside generated_images_dir to prevent path traversal."""
    if not SAFE_FILENAME_PATTERN.match(filename):
        return None

    base_dir = (images_dir or settings.generated_images_dir).resolve()
    candidate = (base_dir / filename).resolve()
    try:
        candidate.relative_to(base_dir)
    except ValueError:
        return None
    return candidate


def safe_delete_image_file(image_path: str | None, images_dir: Path | None = None) -> None:
    """Safely remove a generated image file from disk if it exists."""
    if not image_path:
        return
    filename = Path(image_path).name
    resolved = resolve_safe_image_path(filename, images_dir=images_dir)
    if resolved and resolved.is_file():
        try:
            resolved.unlink()
        except OSError:
            pass


def _encode_inline_data_url(png_bytes: bytes) -> str:
    """Encode a compact JPEG data URL for reliable serverless rendering without /tmp 404s."""
    with Image.open(io.BytesIO(png_bytes)) as img:
        rgb = img.convert("RGB")
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=90, optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"


async def _maybe_enrich_short_prompt(prompt: str, config: Settings) -> str | None:
    """Expand very short prompts into vivid diffusion descriptions via Gemini when available."""
    words = prompt.strip().split()
    if len(words) >= 12 or not config.gemini_configured:
        return None
    try:
        enhancer = GeminiTextProvider(
            api_key=config.gemini_api_key,
            model=config.gemini_text_model,
            timeout=10,
        )
        res = await enhancer.generate_text(
            prompt=f"Turn this short request into one concise, vivid visual image-generation prompt (under 35 words, no quotes, no preamble): {prompt}",
            system_instruction="You write crisp, photorealistic, well-composed prompts for AI image models. Output only the single prompt sentence.",
            temperature=0.6,
            max_tokens=80,
        )
        enriched = res.text.strip().strip('"').strip("'")
        if 8 <= len(enriched) <= 320:
            return enriched
    except Exception:
        pass
    return None


async def generate_and_store_images(
    request: ImageGenerateRequest,
    db: Session,
    *,
    config: Settings = settings,
    provider_override: ImageProvider | None = None,
) -> list[GenerationItem]:
    """Invoke the configured image provider, validate & save images, and persist records in SQLite."""
    provider = provider_override or get_image_provider(config)

    effective_prompt = request.prompt
    enriched_prompt: str | None = None
    if provider_override is None and provider.provider_name == "pollinations":
        enriched_prompt = await _maybe_enrich_short_prompt(request.prompt, config)
        if enriched_prompt:
            effective_prompt = enriched_prompt

    result = await provider.generate_images(
        prompt=effective_prompt,
        aspect_ratio=request.aspect_ratio,
        dimensions=request.dimensions,
        quality=request.quality,
        num_images=request.num_images,
    )

    config.generated_images_dir.mkdir(parents=True, exist_ok=True)
    saved_items: list[GenerationItem] = []

    for image_payload in result.images:
        png_bytes, actual_width, actual_height = validate_and_normalize_image(image_payload.data)
        data_url = _encode_inline_data_url(png_bytes)
        filename = f"gen_{uuid.uuid4().hex[:16]}.png"
        file_path = config.generated_images_dir / filename
        file_path.write_bytes(png_bytes)

        relative_path = f"generated_images/{filename}"
        params = {
            "aspect_ratio": request.aspect_ratio,
            "requested_dimensions": request.dimensions,
            "actual_dimensions": f"{actual_width}x{actual_height}",
            "quality": request.quality,
            "num_images": request.num_images,
        }

        record = Generation(
            generation_type="image",
            prompt=request.prompt,
            content=image_payload.revised_prompt or enriched_prompt,
            image_path=relative_path,
            provider=result.provider,
            model_name=result.model,
            parameters_json=json.dumps(params),
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        serialized = serialize_generation(record)
        serialized.image_data_url = data_url
        saved_items.append(serialized)

    return saved_items
