"""API routes for querying and managing persistent generation history."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.generation import Generation
from app.schemas.generation import DeleteResponse, GenerationItem, HistoryListResponse
from app.services.image_service import safe_delete_image_file
from app.services.text_service import serialize_generation

router = APIRouter(prefix="/api/history", tags=["Generation History"])


@router.get(
    "",
    response_model=HistoryListResponse,
    summary="List generation history with optional filtering and pagination",
)
def list_history(
    generation_type: Literal["text", "image"] | None = Query(
        default=None,
        alias="type",
        description="Optional filter: 'text' or 'image'.",
    ),
    search: str | None = Query(
        default=None,
        max_length=200,
        description="Optional case-insensitive search against prompt or content.",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> HistoryListResponse:
    """Return persisted text/image generations newest-first."""
    base_query = select(Generation)
    count_query = select(func.count(Generation.id))

    if generation_type is not None:
        base_query = base_query.where(Generation.generation_type == generation_type)
        count_query = count_query.where(Generation.generation_type == generation_type)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        search_filter = Generation.prompt.ilike(pattern) | Generation.content.ilike(pattern)
        base_query = base_query.where(search_filter)
        count_query = count_query.where(search_filter)

    total = db.execute(count_query).scalar_one()
    records = (
        db.execute(
            base_query.order_by(desc(Generation.created_at), desc(Generation.id))
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )

    return HistoryListResponse(
        items=[serialize_generation(r) for r in records],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{generation_id}",
    response_model=GenerationItem,
    summary="Retrieve a single generation record by ID",
)
def get_history_item(
    generation_id: int,
    db: Session = Depends(get_db),
) -> GenerationItem:
    """Fetch a single generation record or return 404 if not found."""
    record = db.get(Generation, generation_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Generation with ID {generation_id} was not found.",
        )
    return serialize_generation(record)


@router.delete(
    "/{generation_id}",
    response_model=DeleteResponse,
    summary="Delete an individual history record",
)
def delete_history_item(
    generation_id: int,
    db: Session = Depends(get_db),
) -> DeleteResponse:
    """Delete a single generation from SQLite and remove its local image file if applicable."""
    record = db.get(Generation, generation_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Generation with ID {generation_id} was not found.",
        )

    image_path = record.image_path
    db.delete(record)
    db.commit()

    if image_path:
        safe_delete_image_file(image_path, images_dir=settings.generated_images_dir)

    return DeleteResponse(
        deleted_count=1,
        message=f"Deleted generation #{generation_id}.",
    )


@router.delete(
    "",
    response_model=DeleteResponse,
    summary="Clear all generation history records",
)
def clear_all_history(
    db: Session = Depends(get_db),
) -> DeleteResponse:
    """Delete all records from the generations table and clean up stored generated images."""
    records = db.execute(select(Generation)).scalars().all()
    count = len(records)
    image_paths = [r.image_path for r in records if r.image_path]

    for record in records:
        db.delete(record)
    db.commit()

    for path in image_paths:
        safe_delete_image_file(path, images_dir=settings.generated_images_dir)

    return DeleteResponse(
        deleted_count=count,
        message=f"Cleared {count} history record(s).",
    )
