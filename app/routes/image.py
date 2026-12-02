"""API routes for AI image generation and secure image delivery/download."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.schemas.generation import ImageGenerateRequest, ImageGenerateResponse
from app.services.image_service import generate_and_store_images, resolve_safe_image_path

router = APIRouter(tags=["Image Generation"])


@router.post(
    "/api/image/generate",
    response_model=ImageGenerateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate image(s) using the configured AI image provider",
)
async def generate_image_endpoint(
    payload: ImageGenerateRequest,
    db: Session = Depends(get_db),
) -> ImageGenerateResponse:
    """Validate input, call the real AI image provider, save images + DB records, and return results."""
    generations = await generate_and_store_images(payload, db, config=settings)
    return ImageGenerateResponse(generations=generations, count=len(generations))


@router.get(
    "/api/images/{filename}",
    summary="Serve or download a generated image file securely",
)
def get_generated_image(
    filename: str,
    download: bool = Query(default=False, description="Set true to force file download."),
) -> FileResponse:
    """Return a validated image file from generated_images/ without allowing path traversal."""
    resolved = resolve_safe_image_path(filename, images_dir=settings.generated_images_dir)
    if resolved is None or not resolved.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Requested image file was not found.",
        )

    headers = {}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{resolved.name}"'

    return FileResponse(
        path=resolved,
        media_type="image/png",
        filename=resolved.name if download else None,
        headers=headers,
    )
