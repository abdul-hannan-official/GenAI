"""API routes for AI text generation."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.schemas.generation import TextGenerateRequest, TextGenerateResponse
from app.services.text_service import generate_and_store_text

router = APIRouter(prefix="/api/text", tags=["Text Generation"])


@router.post(
    "/generate",
    response_model=TextGenerateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate text using the configured LLM provider",
)
async def generate_text_endpoint(
    payload: TextGenerateRequest,
    db: Session = Depends(get_db),
) -> TextGenerateResponse:
    """Validate input, call the real AI text provider, save to SQLite, and return the result."""
    generation = await generate_and_store_text(payload, db, config=settings)
    return TextGenerateResponse(generation=generation)
